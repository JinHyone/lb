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

PATTERN = re.compile(r'/성장(?: (?:[1-9][0-9]{0,2}|전체))?|/키워드분석(?: (?:어제|7|30))?')
STOP=set('그냥 진짜 너무 정말 근데 그리고 그래서 아니 이거 저거 그거 하는 있는 없는 오늘 내일 어제 제가 저는 우리 너희 모두 지금 여기 저기 안녕 http https www com 뭐해 뭐야 어떻게 감사합니다 안녕하세요 그러니까 그렇구나 맞아 맞아요 네네 일단 약간 뭔가 정도 생각 사람 경우 사실 이번 다음 때문 관련 대한 통해 같이 다시 계속 완전 역시'.split())
# Conversational fillers, pronouns, demonstratives and common reactions.
STOP.update("""나도 내가 나는 나를 나랑 나한테 나에게 나만 나부터 너도 네가 니가 너가 너는 너를 너랑 너한테 너에게 너만 저도 저희 저희는 저희가 우리도 우리가 우리는 우리들 너희들 다들 다같이 각자 서로 누구 누가 누구도 누구나 아무나 아무도 아무것 아무거나 아무튼 어쨌든 하여튼 어차피 그래 그럼 그러면 그렇지 그렇네 그렇다 그런 그런거 그렇게 그랬어 그랬구나 이렇다 이런 이런거 이렇게 저런 저렇게 어떤 어느 무슨 뭐가 뭐를 뭐든 뭐라도 뭔데 뭘까 뭘로 뭔지 뭔가 이제 이제는 이미 아직 아직도 방금 아까 나중에 먼저 바로 그냥 좀더 조금 조금씩 많이 거의 항상 가끔 자꾸 또다시 한번 한참 잠깐 잠시 결국 대충 혹시 만약 아마 아마도 물론 특히 오히려 별로 딱히 차라리 도대체 대체 아무리 정말로 진짜로 너무나 엄청 엄청나게 되게 상당히 굉장히 제일 가장 더더욱 어어 응응 아니야 아니에요 아냐 아님 아닌데 맞네 맞지 맞음 맞습니다 알겠어 알았어 몰라 모르겠어 모르겠다 알아 알지 알겠네 괜찮아 괜찮네 좋아 좋네 좋겠다 싫어 됐어 됐다 된다 되네 되지 있어 없어 있음 없음 있네 없네 있는데 없는데 한다 했다 하고 하면 해서 하네 하지 하자 해요 해줘 해봐 해도 하는거 한거 할거 될거 그런듯 그런가 그런지 그런건 이런건 저런건 그니까 그러게 그러네 그러지 그러고 그러다 그러던 그치 그쵸 그죠 글쎄 뭐지 뭐임 왜요 왜냐면 어쩌면 어쩌라고 어떡해 어때 어떠냐 어쩌지 등등 기타 이상 이하 이외 만큼 대로 정도 것들 거기 이것 저것 그것 여기서 거기서 저기서 이쪽 저쪽 그쪽 이분 저분 그분 이게 그게 저게 이건 그건 저건 이걸 그걸 저걸 이거는 그거는 저거는 ㅋㅋㅋ ㅎㅎㅎ lol lmao yeah yep nope okay ok thanks thank hello hi btw the and you your this that just really very also then now there here what why how are was were have has had with from for not but can will would could should""".split())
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

# Analysis-only filtering. Raw messages and chat/XP totals remain unchanged.
STOP.update("""아 그렇습니다 그렇습니다만 그렇잖아 그렇잖아요 그렇고 그렇지만 그러면은 그랬다 그랬지 그랬네 그랬어요 그래요 그래도 그래야 그래가지고 그렇다면 그렇다고 그렇지요 그랬는데 이러다 이러면 이러니까 이러고 저러고 아무튼간에 아무래도 아무튼요 하긴 하긴해 맞아맞아 맞아요 맞네 맞다 맞지맞지 알았어요 알겠어요 알겠습니다 모르겠어요 감사해 감사합니다 고마워 고마워요 고맙습니다 죄송합니다 미안해 미안합니다 수고 수고해 수고했어 수고하세요 안녕히 잘자 잘자요 굿밤 굿모닝 안뇽 하이 바이 넵 넹 네에 네엡 오케이 오키 오키도키 헐헐 우와 와우 대박 헐 진심 레알 ㄹㅇ ㅇㅇ ㅇㅋ ㄱㄱ ㅊㅋ ㅋㅋ ㅎㅎ ㅠㅠ ㅜㅜ""".split())
# Remove conversational forms before and after morphological normalization.
_FILLER_PATTERN = re.compile(r'^(?:[ㅋㅎㅠㅜㅡㅇ]+|(?:아|어|오|와|음|흠|응|네|넹|넵|예|ㅇ|ㅋ|ㅎ){2,}|(?:ha|he|lol|lmao)+)$', re.I)
_REACTION = re.compile(r'^(?:그러|그랬|그렇|이러|저러|맞았|맞는|맞을|알겠|알았|모르겠|괜찮|감사합|고마워|죄송합|미안하|수고했|수고하)(?:다|어|어어|어요|아요|네요|네|지|죠|군|구나|습니다|는데|지만|다고|나|요|해|했어|했다|해요|했어요)?$')
_PARTICLES = re.compile(r'(?:으로부터|에게서는|에서는|으로는|에게는|이라는|이라고|이랑은|이라도|까지는|부터는|에는|에서|에게|한테|까지|부터|으로|처럼|보다|인데|이랑|하고|은|는|이|가|을|를|에|도|와|과|랑|로)$')

def _noise(word):
    w=unicodedata.normalize('NFKC',word).lower().strip()
    return not w or w in STOP or bool(_FILLER_PATTERN.fullmatch(w) or _REACTION.fullmatch(w))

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

def _fallback_tokens(text):
    words=[]
    for w in re.findall(r'[가-힣]{2,}|[A-Za-z]{2,}',text):
        w=w.lower()
        if _noise(w): continue
        m=_PARTICLES.search(w)
        if m and m.start()>=2:
            w=w[:m.start()]
        if not _noise(w): words.append(w)
    return words

def _clean(text):
    text=unicodedata.normalize('NFKC',text or '').strip()
    if text.startswith('/'): return ''
    text=re.sub(r'https?://\S+|www\.\S+|\S+@\S+|@\S+|\d[\d\s-]{5,}', ' ',text, flags=re.I)
    text=re.sub(r'[ㄱ-ㅎㅏ-ㅣᄀ-ᇿ]+', ' ',text)
    return text.strip()

def is_topic_message(text):
    """Exclude filler-only messages from keyword analysis denominators."""
    clean=_clean(text)
    tokens=re.findall(r'[가-힣]+|[A-Za-z]+',clean)
    for token in tokens:
        if _noise(token): continue
        normalized=token.lower()
        match=_PARTICLES.search(normalized)
        if match and match.start()>=2: normalized=normalized[:match.start()]
        if len(normalized)>=2 and not _noise(normalized):
            return True
    return False

def keyword_terms(text, excluded=(), dictionary=()):
    blocked={unicodedata.normalize('NFKC', w).strip().lower() for w in excluded}
    text=_clean(text)
    words=keyword_tokens(text,dictionary) if dictionary else keyword_tokens(text)
    words += [w for w in dictionary if re.search(r"(?<![가-힣A-Za-z])"+re.escape(w),text,re.I)]
    result=set()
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
