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
STOP=set('그냥 진짜 너무 정말 근데 그리고 그래서 아니 이거 저거 그거 하는 있는 없는 오늘 내일 어제 제가 저는 우리 너희 모두 지금 여기 저기 안녕 http https www com 뭐해 뭐야 어떻게 감사합니다 안녕하세요 그러니까 그렇구나 맞아 맞아요 네네 일단 약간 뭔가 정도 생각 사람 경우 사실 이번 다음 때문 관련 대한 통해 같이 다시 계속 완전 역시'.split())
from functools import lru_cache
import math
import unicodedata
import logging
import asyncio
import json
import time as clock

@lru_cache(maxsize=2)
def _kiwi(dictionary=()):
    try:
        from kiwipiepy import Kiwi
        analyzer = Kiwi(num_workers=1)
        for word in dictionary: analyzer.add_user_word(word, "NNP")
        return analyzer
    except Exception:
        logging.getLogger(__name__).warning('Kiwi unavailable; using lightweight keyword tokenizer')
        return None

_SUFFIX = re.compile(r'(?:에서는|에게는|으로는|이라도|에는|에서|에게|한테|까지|부터|으로|처럼|보다|이라|인데|이랑|하고|했어요|했어|하는데|합니다|하다|하는|했지|이야|이라서|은|는|이|가|을|를|에|도|와|과|랑|로)$')

def keyword_tokens(text, dictionary=()):
    analyzer = _kiwi(dictionary)
    if analyzer is not None:
        tokens = analyzer.tokenize(text)
        words = [t.form for t in tokens if t.tag in ('NNG','NNP','SL') and len(t.form)>=2]
        for a,b in zip(tokens,tokens[1:]):
            if a.tag in ('NNG','NNP') and b.tag in ('NNG','NNP') and 0 <= b.start-a.start-a.len <= 1 and len(a.form+b.form)>=4 and a.form not in STOP and b.form not in STOP:
                words.append(a.form+' '+b.form)
        return words
    words=[]
    for w in re.findall(r'[가-힣]{2,}|[A-Za-z]{2,}',text):
        if w in STOP: continue
        # Conservative fallback: remove at most one suffix, retaining two syllables.
        m=_SUFFIX.search(w)
        if m and m.start()>=2: w=w[:m.start()]
        words.append(w)
    return words

def _clean(text):
    text=unicodedata.normalize('NFKC',text or '').strip()
    if text.startswith('/'): return ''
    return re.sub(r'https?://\S+|www\.\S+|\S+@\S+|@\S+|\d[\d\s-]{5,}|[ㄱ-ㅎㅏ-ㅣ]+', ' ',text)

def keyword_analysis(records, previous=(), excluded=(), dictionary=()):
    blocked=STOP | set(excluded)
    def terms(text):
        words=keyword_tokens(text,dictionary) if dictionary else keyword_tokens(text)
        words += [w for w in dictionary if re.search(r"(?<![가-힣A-Za-z])"+re.escape(w),text,re.I)]
        return {w.lower() for w in words if len(w)>=2 and not any(part in blocked for part in w.lower().split())}
    counts=Counter(); users={}; baseline=Counter(); total=0; prev_total=0; participants=set()
    for uid,text in records:
        text=_clean(text)
        if not text.strip(): continue
        total+=1; participants.add(uid)
        for w in terms(text):
            counts[w]+=1; users.setdefault(w,set()).add(uid)
    for _,text in previous:
        text=_clean(text)
        if not text.strip(): continue
        prev_total+=1
        baseline.update(terms(text))
    def score(w):
        n=counts[w]; u=len(users[w]); idf=math.log(1+(prev_total+1)/(baseline[w]+1)) if prev_total else 1
        return math.log1p(n)*math.sqrt(u)*min(4,idf)
    ranked=sorted(counts,key=lambda w:(-score(w),-counts[w],w))[:15]
    rising=[]
    if prev_total and total:
        for w,n in counts.items():
            old=baseline[w]/prev_total; new=n/total
            if n>=3 and len(users[w])>=2 and new>old*1.5 and new-old>=0.01:
                rising.append((w,round((new/old-1)*100) if old else None,n,new-old))
    rising.sort(key=lambda x:(-x[3],-x[2],x[0]))
    return {'rising': [list(x[:3]) for x in rising[:5]], 'items':[(w,counts[w]) for w in ranked], 'keyword_details':{w:{'users':len(users[w]),'score':round(score(w),3)} for w in ranked},'summary':[('분석 메시지',f'{total:,}개'),('분석 참여자',f'{len(participants):,}명')]}

def keywords(texts):
    return keyword_analysis((str(i),t) for i,t in enumerate(texts))['items']

_keyword_cache = {}
_keyword_lock = asyncio.Lock()

async def keyword_settings(db):
    row=await (await db.execute("SELECT value FROM bot_metadata WHERE key='keyword_analysis_settings'")).fetchone()
    return json.loads(row[0]) if row else {'excluded':[], 'dictionary':[]}

async def keyword_report(room,start,end):
    def bound(d): return datetime.combine(d,time.min,tzinfo=ZoneInfo(settings.timezone)).astimezone(timezone.utc).isoformat()
    async with _keyword_lock:
        async with db_connect() as db:
            config=await keyword_settings(db)
            key=(room,start,end,tuple(config['excluded']),tuple(config['dictionary']))
            now=clock.monotonic()
            for k,(stamp,_) in list(_keyword_cache.items()):
                if now-stamp>=120: del _keyword_cache[k]
            if key in _keyword_cache: return _keyword_cache[key][1]
            sql="SELECT user_id,message_text FROM messages WHERE chat_id=? AND message_type='text' AND created_at>=? AND created_at<?"
            rows=await (await db.execute(sql,(room,bound(start),bound(end+timedelta(days=1))))).fetchall()
            previous=await (await db.execute(sql,(room,bound(start-(end-start+timedelta(days=1))),bound(start)))).fetchall()
        result=await asyncio.to_thread(keyword_analysis,rows,previous,key[3],key[4])
        if len(_keyword_cache)>=16: _keyword_cache.pop(next(iter(_keyword_cache)))
        _keyword_cache[key]=(clock.monotonic(),result)
        return result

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
        if arg in ('순위','나'):
            rows=await (await db.execute('''SELECT ranked.user_id,COALESCE(u.display_name,'이름 미확인'),COUNT(*) n FROM daily_mvp_results ranked LEFT JOIN users u USING(user_id) WHERE rank=1 AND activity_date<? GROUP BY ranked.user_id,u.display_name ORDER BY n DESC,ranked.user_id''',(today,))).fetchall()
            items=[[r[1],int(r[2])] for r in rows if arg!='나' or r[0]==uid][:10]
            return dict(title='주인공 선정 기록',subtitle=name if arg=='나' else '역대 순위',items=items,summary=[],note='공동 1위 포함')
    if head=='/키워드분석':
        end=today if arg!='어제' else today-timedelta(days=1)
        start=end-timedelta(days=int(arg)-1 if arg.isdigit() else 0)
        result=await keyword_report(room[0],start,end)
        return dict(title='오늘의 키워드' if not arg else '키워드 분석',subtitle=f'{start} ~ {end}',note='',**result)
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
