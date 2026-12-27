"""Public activity reports; historical growth uses recorded daily chat counts."""
from collections import Counter
from datetime import datetime, timedelta, time, timezone
from zoneinfo import ZoneInfo
import re
import math
import json
import logging
import unicodedata
from functools import lru_cache
from .config import settings
def db_connect():
    from .database import db_connect as connect
    return connect()
from .personal import progress

PATTERN = re.compile(r'/성장(?: (?:[1-9][0-9]{0,2}|전체))?|/키워드분석(?: (?:어제|7|30))?')
from .keyword_filters import (
    STOP, _noise, _clean, _fallback_tokens, is_topic_message, extract_name_calls, standalone_names, contextual_keywords,
)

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

def keyword_tokens(text, dictionary=()):
    analyzer = _kiwi(dictionary)
    if analyzer is not None:
        try:
            tokens = analyzer.tokenize(text)
        except Exception:
            logging.getLogger(__name__).exception("Kiwi tokenization failed; using fallback")
            return _fallback_tokens(text)
        words = [t.form for t in tokens if t.tag in ('NNG','NNP','SL') and len(t.form)>=2]
        for a,b in zip(tokens,tokens[1:]):
            if a.tag in ('NNG','NNP') and b.tag in ('NNG','NNP') and 0 <= b.start-a.start-a.len <= 1 and len(a.form+b.form)>=4 and a.form not in STOP and b.form not in STOP:
                words.append(a.form+' '+b.form)
        return words
    return _fallback_tokens(text)

def keyword_terms(text, excluded=(), dictionary=(), names=()):
    blocked={unicodedata.normalize('NFKC', w).strip().lower() for w in excluded}
    text=_clean(text)
    text, called = extract_name_calls(text, names)
    called.update(standalone_names(text, names))
    words=keyword_tokens(text,dictionary) if dictionary else keyword_tokens(text)
    words += [w for w in dictionary if re.search(r"(?<![가-힣A-Za-z])"+re.escape(w),text,re.I)]
    result={w for w in called if w not in blocked and not _noise(w)}
    result.update(p for p in contextual_keywords(text) if p not in blocked and not any(w in blocked for w in p.split()))
    for word in words:
        w=word.lower().strip()
        parts=w.split()
        if not 2<=len(w)<=80 or any(_noise(part) or part in blocked for part in parts) or w in blocked: continue
        result.add(w)
    return result

def keyword_analysis(records, previous=(), excluded=(), dictionary=()):
    counts=Counter(); users={}; baseline=Counter(); total=0; prev_total=0; participants=set()
    for uid,text in records:
        text=_clean(text)
        if not is_topic_message(text): continue
        total+=1; participants.add(uid)
        for w in keyword_terms(text, excluded, dictionary):
            counts[w]+=1; users.setdefault(w,set()).add(uid)
    for _,text in previous:
        text=_clean(text)
        if not is_topic_message(text): continue
        prev_total+=1
        baseline.update(keyword_terms(text, excluded, dictionary))
    return rank_keywords(counts, {w:len(u) for w,u in users.items()}, baseline, total, prev_total, len(participants))

def rank_keywords(counts, users, baseline, total, prev_total, participants):
    def score(w):
        n=counts[w]; u=users[w]; idf=math.log(1+(prev_total+1)/(baseline[w]+1)) if prev_total else 1
        return math.log1p(n)*math.sqrt(u)*min(4,idf)
    ranked=sorted(counts,key=lambda w:(-score(w),-counts[w],w))[:15]
    rising=[]
    if prev_total and total:
        for w,n in counts.items():
            old=baseline[w]/prev_total; new=n/total
            if n>=3 and users[w]>=2 and new>old*1.5 and new-old>=0.01:
                rising.append((w,round((new/old-1)*100) if old else None,n,new-old))
    rising.sort(key=lambda x:(-x[3],-x[2],x[0]))
    return {'rising': [list(x[:3]) for x in rising[:5]], 'items':[(w,counts[w]) for w in ranked], 'keyword_details':{w:{'users':users[w],'score':round(score(w),3)} for w in ranked},'summary':[('분석 메시지',f'{total:,}개'),('분석 참여자',f'{participants:,}명')]}

def keywords(texts):
    return keyword_analysis((str(i),t) for i,t in enumerate(texts))['items']


async def keyword_settings(db):
    row=await (await db.execute("SELECT value FROM bot_metadata WHERE key='keyword_analysis_settings'")).fetchone()
    try:
        raw = json.loads(row[0]) if row else {}
        if not isinstance(raw, dict): raise ValueError("invalid keyword settings")
        return {key: [v for v in raw.get(key, []) if isinstance(v, str)] if isinstance(raw.get(key), list) else [] for key in ('excluded', 'dictionary')}
    except (ValueError, TypeError):
        logging.getLogger(__name__).warning('Invalid keyword settings; using defaults')
        return {'excluded': [], 'dictionary': []}

async def keyword_report(room,start,end):
    from .keyword_index import query_report
    return await query_report(room,start,end)

async def report(command,uid,name,api):
    head,*args=command.split(); arg=args[0] if args else ''
    today=datetime.now(ZoneInfo(settings.timezone)).date()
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
        end=today if arg!='어제' else today-timedelta(days=1)
        start=end-timedelta(days=int(arg)-1 if arg.isdigit() else 0)
        result=await keyword_report(room[0],start,end)
        return dict(title='오늘의 키워드' if not arg else '키워드 분석',subtitle=f'{start} ~ {end}',note='',**result)
    return None

def fallback(p):
    return '\n'.join([p['title'],p['subtitle'],*[f'{k}: {v}' for k,v in p['summary']],*[f'{i+1}. {k} · {v:,}' for i,(k,v) in enumerate(p.get('items',[]))],p.get('note','')]).strip()
