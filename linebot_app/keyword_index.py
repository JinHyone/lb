"""Restart-safe bounded background indexing. Empty word denotes a clean message."""
import asyncio
import hashlib
import json
import logging
from collections import Counter
from datetime import datetime, timedelta, time, timezone
from zoneinfo import ZoneInfo
from .config import settings
from .fun_reports import db_connect, keyword_settings, keyword_terms, _clean, rank_keywords, is_topic_message

log = logging.getLogger(__name__)
BATCH = 200

def signature(config):
    return hashlib.sha256(json.dumps(['v8-unsent',settings.timezone,config],sort_keys=True).encode()).hexdigest()

async def index_config(db, room):
    config = await keyword_settings(db)
    rows = await db.conn.fetch(
        """SELECT DISTINCT u.display_name FROM users u
           WHERE u.display_name IS NOT NULL AND EXISTS (
               SELECT 1 FROM messages m WHERE m.chat_id=$1 AND m.user_id=u.user_id
           )""", room)
    # Extract a single name from decorated LINE display names.
    import re
    names = set()
    for row in rows:
        chunks = re.findall(r'[가-힣A-Za-z0-9]+', row[0])
        if len(chunks) == 1 and 2 <= len(chunks[0]) <= 20:
            names.add(chunks[0])
    config['names'] = sorted(names)
    return config

def bound(day):
    return datetime.combine(day,time.min,tzinfo=ZoneInfo(settings.timezone)).astimezone(timezone.utc).isoformat()

def tokenize_batch(rows, config):
    counts=Counter(); done=[]
    for mid,uid,text,stamp in rows:
        day=datetime.fromisoformat(stamp).astimezone(ZoneInfo(settings.timezone)).date()
        done.append((mid,day))
        text=_clean(text)
        if not is_topic_message(text): continue
        uid=uid or ''
        counts[day,uid,'']+=1
        for word in keyword_terms(text,tuple(config['excluded']),tuple(config['dictionary']), tuple(config.get('names', ()))):
            counts[day,uid,word]+=1
    return done,counts

async def index_batch():
    async with db_connect() as db:
        conn=db.conn
        room=await conn.fetchval("SELECT value FROM bot_metadata WHERE key='main_stats_room'")
        if not room: return 0
        config=await index_config(db, room); sig=signature(config)
        async with conn.transaction():
            await conn.execute('SELECT pg_advisory_xact_lock(724902)')
            old=await conn.fetchval('SELECT signature FROM keyword_index_state WHERE room=$1',room)
            if old!=sig:
                await conn.execute('DELETE FROM keyword_index_daily WHERE room=$1',room)
                await conn.execute('DELETE FROM keyword_index_done WHERE room=$1',room)
                await conn.execute('INSERT INTO keyword_index_state VALUES($1,$2) ON CONFLICT(room) DO UPDATE SET signature=excluded.signature',room,sig)
        today=datetime.now(ZoneInfo(settings.timezone)).date(); cutoff=today-timedelta(days=59)
        rows=await conn.fetch("""SELECT m.id,m.user_id,m.message_text,m.created_at FROM messages m WHERE m.chat_id=$1 AND m.unsent_at IS NULL AND m.message_type='text' AND m.created_at >= $2 AND NOT EXISTS(SELECT 1 FROM keyword_index_done d WHERE d.room=$1 AND d.message_id=m.id) ORDER BY m.id DESC LIMIT $3""",room,bound(cutoff),BATCH)
    if not rows: return 0
    done,counts=await asyncio.to_thread(tokenize_batch,rows,config)
    async with db_connect() as db:
        conn=db.conn
        async with conn.transaction():
            await conn.execute('SELECT pg_advisory_xact_lock(724902)')
            if await conn.fetchval('SELECT signature FROM keyword_index_state WHERE room=$1',room)!=sig or signature(await index_config(db, room))!=sig: return 0
            if await conn.fetchval('SELECT EXISTS(SELECT 1 FROM messages WHERE id=ANY($1::bigint[]) AND unsent_at IS NOT NULL)',[mid for mid,_ in done]): return 0
            if await conn.fetchval('SELECT EXISTS(SELECT 1 FROM keyword_index_done WHERE room=$1 AND message_id=ANY($2::bigint[]))',room,[mid for mid,_ in done]): return 0
            await conn.executemany('INSERT INTO keyword_index_done VALUES($1,$2,$3)',[(room,mid,day) for mid,day in done])
            await conn.executemany('INSERT INTO keyword_index_daily VALUES($1,$2,$3,$4,$5) ON CONFLICT(room,day,user_id,word) DO UPDATE SET n=keyword_index_daily.n+excluded.n',[(room,day,uid,w,n) for (day,uid,w),n in counts.items()])
            await conn.execute('DELETE FROM keyword_index_daily WHERE room=$1 AND day<$2',room,cutoff)
            await conn.execute('DELETE FROM keyword_index_done WHERE room=$1 AND day<$2',room,cutoff)
    return len(done)

async def index_loop():
    while True:
        try:
            n=await index_batch()
            if n: log.info('Keyword index: %d messages indexed',n)
            await asyncio.sleep(0.25 if n else 5)
        except asyncio.CancelledError: raise
        except Exception:
            log.exception('Keyword indexing failed')
            await asyncio.sleep(10)

async def query_report(room,start,end):
    prev=start-(end-start+timedelta(days=1))
    async with db_connect() as db:
        conn=db.conn
        async with conn.transaction(isolation='repeatable_read',readonly=True):
            config=await index_config(db, room)
            ready=await conn.fetchval('SELECT signature FROM keyword_index_state WHERE room=$1',room)==signature(config)
            rows=await conn.fetch('''SELECT word,COALESCE(SUM(n) FILTER(WHERE day >= $2),0) AS current, COUNT(DISTINCT user_id) FILTER(WHERE day >= $2) AS users,COALESCE(SUM(n) FILTER(WHERE day < $2),0) AS previous FROM keyword_index_daily WHERE room=$1 AND day BETWEEN $3 AND $4 GROUP BY word''',room,start,prev,end) if ready else []
            pending=not ready or await conn.fetchval('''SELECT EXISTS(SELECT 1 FROM messages m WHERE chat_id=$1 AND unsent_at IS NULL AND message_type='text' AND created_at >= $2 AND created_at < $3 AND NOT EXISTS(SELECT 1 FROM keyword_index_done d WHERE d.room=$1 AND d.message_id=m.id))''',room,bound(prev),bound(end+timedelta(days=1)))
    counts=Counter(); users={}; baseline=Counter(); total=prev_total=participants=0
    for w,n,u,b in rows:
        if not w: total,participants,prev_total=int(n),int(u),int(b); continue
        if n: counts[w]=int(n); users[w]=int(u)
        baseline[w]=int(b)
    result=rank_keywords(counts,users,baseline,total,prev_total,participants)
    if pending:
        result['summary'].append(('분석 상태','집계 진행 중'))
        result['rising']=[]
    result['index_pending']=bool(pending)
    return result
