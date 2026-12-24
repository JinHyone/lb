"""Public activity reports; historical growth uses recorded daily chat counts."""
from collections import Counter
from datetime import datetime, timedelta, time, timezone
from zoneinfo import ZoneInfo
import re
from .config import settings
def db_connect():
    from .database import db_connect as connect
    return connect()
from .personal import progress

PATTERN = re.compile(r'/성장(?: (?:[1-9][0-9]{0,2}|전체))?|/주인공(?: (?:어제|순위|나))?|/키워드분석(?: (?:어제|7|30))?')
STOP=set('그냥 진짜 너무 정말 근데 그리고 그래서 아니 이거 저거 그거 하는 있는 없는 오늘 내일 어제 제가 저는 우리 너희 모두 지금 여기 저기 안녕 http https www com'.split())

from functools import lru_cache

@lru_cache(maxsize=1)
def _kiwi():
    from kiwipiepy import Kiwi
    return Kiwi()

def keyword_tokens(text):
    # Optional analyzer; regex fallback for deployments without a compatible wheel.
    try:
        from kiwipiepy import Kiwi
    except ImportError:
        return re.findall(r'[가-힣]{2,12}', text)
    return [t.form for t in _kiwi().tokenize(text) if t.tag in ('NNG','NNP') and len(t.form)>=2]

def keywords(texts):
    counts=Counter()
    for text in texts:
        if not text or text.lstrip().startswith('/'): continue
        text=re.sub(r'https?://\S+|www\.\S+|\S+@\S+|@\S+|\d[\d\s-]{5,}', ' ',text)
        counts.update(set(w.lower() for w in keyword_tokens(text) if w not in STOP))
    return sorted(counts.items(),key=lambda x:(-x[1],x[0]))[:15]

async def finalize_mvp(today=None):
    """Freeze completed days atomically; restart-safe, including missed days."""
    today = today or datetime.now(ZoneInfo(settings.timezone)).date()
    async with db_connect() as db:
        async with db.conn.transaction():
            await db.conn.execute("SELECT pg_advisory_xact_lock(724901)")
            await db.conn.execute("""WITH new_days AS (
                INSERT INTO daily_mvp_days(activity_date)
                SELECT DISTINCT activity_date FROM daily_user_message_stats WHERE activity_date < $1
                ON CONFLICT DO NOTHING RETURNING activity_date
            ), ranked AS (
                SELECT s.activity_date,s.user_id,s.message_count,
                RANK() OVER(PARTITION BY s.activity_date ORDER BY s.message_count DESC) AS rank
                FROM daily_user_message_stats s JOIN new_days d USING(activity_date)
                WHERE s.message_count>0
            ) INSERT INTO daily_mvp_results(activity_date,user_id,message_count,rank)
            SELECT activity_date,user_id,message_count,rank FROM ranked WHERE rank<=3""", today)

async def mvp_loop():
    import asyncio, logging
    while True:
        try:
            await finalize_mvp()
        except asyncio.CancelledError:
            raise
        except Exception:
            logging.getLogger(__name__).exception('주인공 기록 저장 실패')
        await asyncio.sleep(30)

async def report(command,uid,name,api):
    from .services import verified_members
    head,*args=command.split(); arg=args[0] if args else ''
    today=datetime.now(ZoneInfo(settings.timezone)).date()
    if head=='/주인공' and arg:
        await finalize_mvp(today)
    async with db_connect() as db:
        room=await (await db.execute("SELECT value FROM bot_metadata WHERE key='main_stats_room'")).fetchone()
        if not room: return None
        if head=='/성장':
            rows=await (await db.execute('SELECT activity_date,message_count FROM daily_user_message_stats WHERE user_id=? AND activity_date<=? ORDER BY activity_date',(uid,today))).fetchall()
            total=await (await db.execute('SELECT total_count FROM user_message_stats WHERE user_id=?',(uid,))).fetchone()
            offset=await (await db.execute('SELECT xp_offset FROM admin_user_edits WHERE user_id=?',(uid,))).fetchone()
            days={r[0]:int(r[1]) for r in rows}; start=min(days,default=today) if arg=='전체' else today-timedelta(days=min(365,int(arg or 30))-1)
            running=sum(n for d,n in days.items() if d<start); points=[]; day=start
            while day<=today:
                running+=days.get(day,0); points.append([day.isoformat(),running,progress(running)[0]]); day+=timedelta(days=1)
            current=max(0,int(total[0] if total else 0)+int(offset[0] if offset else 0))
            audit=await (await db.execute("SELECT created_at,field,before_value,after_value FROM admin_data_audit WHERE user_id=? AND field IN ('xp','level') ORDER BY created_at,id",(uid,))).fetchall()
            changes=Counter()
            for stamp,field,before,after in audit:
                changes[stamp.astimezone(ZoneInfo(settings.timezone)).date()]+=int(after)-int(before)
            # Reconcile against current XP, including any older unrecorded adjustments.
            baseline=current-sum(days.values())-sum(changes.values())
            adjusted=[]; running=baseline+sum(n for d,n in days.items() if d<start)+sum(n for d,n in changes.items() if d<start)
            for date,_,_ in points:
                day=datetime.fromisoformat(date).date(); running+=days.get(day,0)+changes.get(day,0)
                xp=max(0,running); adjusted.append([date,xp,progress(xp)[0]])
            points=adjusted
            from .personal import required
            level, remainder=progress(current)[:2]
            avg=sum(days.get(today-timedelta(days=i),0) for i in range(1,8))/7
            import math
            eta=f'약 {math.ceil((required(level)-remainder)/avg)}일' if avg else '예측 불가'

            return dict(title='성장 그래프',subtitle=f'{name} · {start} ~ {today}',summary=[['현재 레벨',f'Lv. {progress(current)[0]}'],['현재 경험치',f'{current:,} EXP'],['기간 유효 채팅',f'{sum(n for d,n in days.items() if d>=start):,}개']],points=points,note='다음 레벨: '+eta+' · 최근 7일 평균 기준')
        if head=='/키워드분석':
            end=today if arg!='어제' else today-timedelta(days=1); start=end-timedelta(days=int(arg)-1 if arg.isdigit() else 0)
            def bound(d): return datetime.combine(d,time.min,tzinfo=ZoneInfo(settings.timezone)).astimezone(timezone.utc).isoformat()
            rows=await (await db.execute("SELECT message_text FROM messages WHERE chat_id=? AND message_type='text' AND created_at>=? AND created_at<?",(room[0],bound(start),bound(end+timedelta(days=1))))).fetchall()
            return dict(title='오늘의 키워드' if not arg else '키워드 분석',subtitle=f'{start} ~ {end}',items=keywords(r[0] for r in rows),summary=[],note='')
        if arg in ('순위','나'):
            rows=await (await db.execute('''SELECT ranked.user_id,COALESCE(u.display_name,'이름 미확인'),COUNT(*) n FROM daily_mvp_results ranked LEFT JOIN users u USING(user_id) WHERE rank=1 AND activity_date<? GROUP BY ranked.user_id,u.display_name ORDER BY n DESC,ranked.user_id''',(today,))).fetchall()
            items=[[r[1],int(r[2])] for r in rows if arg!='나' or r[0]==uid][:10]
            return dict(title='주인공 선정 기록',subtitle=name if arg=='나' else '역대 순위',items=items,summary=[],note='공동 1위 포함')
    members=await verified_members(api) if not arg else None
    day=today-timedelta(days=1) if arg=='어제' else today
    async with db_connect() as db:
        if arg=='어제':
            rows=await (await db.execute("SELECT COALESCE(u.display_name,'이름 미확인'),s.message_count FROM daily_mvp_results s LEFT JOIN users u USING(user_id) WHERE activity_date=? ORDER BY rank,s.user_id LIMIT 3",(day,))).fetchall()
        else:
            rows=await (await db.execute("SELECT COALESCE(u.display_name,'이름 미확인'),s.message_count FROM daily_user_message_stats s LEFT JOIN users u USING(user_id) WHERE activity_date=? AND message_count>0 AND (?::text[] IS NULL OR s.user_id=ANY(?::text[])) ORDER BY message_count DESC,s.user_id LIMIT 3",(day,members,members))).fetchall()
    return dict(title='오늘의 주인공' if not arg else '어제의 주인공',subtitle=str(day),items=[[r[0],int(r[1])] for r in rows],summary=[],note='')

def fallback(p):
    return '\n'.join([p['title'],p['subtitle'],*[f'{k}: {v}' for k,v in p['summary']],*[f'{i+1}. {k} · {v:,}' for i,(k,v) in enumerate(p.get('items',[]))],p.get('note','')]).strip()
