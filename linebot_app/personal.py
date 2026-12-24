"""Personal progression derived from durable, already deduplicated main-room aggregates."""
import math
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
from .config import settings

from .command_registry import COMMANDS

def required(level):
    if level < 1: raise ValueError('level must be positive')
    return round(15*level+100*math.log(level))

def progress(total):
    remaining=max(0,int(total)); level=1
    while remaining >= required(level):
        remaining-=required(level); level+=1
    return level,remaining,required(level)

def streaks(days,today):
    active=sorted(d for d,n in days.items() if n>0 and d<=today)
    best=run=0; previous=None
    for day in active:
        run=run+1 if previous and day-previous==timedelta(days=1) else 1
        best=max(best,run); previous=day
    return (run if previous in (today,today-timedelta(days=1)) else 0),best

async def snapshot(user_id, threshold=None, name=None, member_ids=None):
    from .database import db_connect
    now=datetime.now(ZoneInfo(settings.timezone)); today=now.date(); week=today-timedelta(days=today.weekday()); month=today-timedelta(days=29)
    async with db_connect() as db:
        room=await (await db.execute("SELECT value FROM bot_metadata WHERE key='main_stats_room'")).fetchone()
        if not room: return None
        rows=await (await db.execute('SELECT activity_date,message_count FROM daily_user_message_stats WHERE user_id=? AND activity_date<=? ORDER BY activity_date',(user_id,today))).fetchall()
        totals=await (await db.execute('SELECT total_count FROM user_message_stats WHERE user_id=?',(user_id,))).fetchone()
        total=int(totals[0]) if totals else 0
        adjustment=await (await db.execute('SELECT xp_offset FROM admin_user_edits WHERE user_id=?',(user_id,))).fetchone()
        experience=max(0,total+(int(adjustment[0]) if adjustment else 0))
        ranks=[]
        for start in (today,week,month):
            row=await (await db.execute('''WITH counts AS (SELECT user_id,SUM(message_count) n FROM daily_user_message_stats WHERE activity_date BETWEEN ? AND ? AND (?::text[] IS NULL OR user_id=ANY(?::text[])) GROUP BY user_id), mine AS (SELECT SUM(message_count) n FROM daily_user_message_stats WHERE activity_date BETWEEN ? AND ? AND user_id=?) SELECT (SELECT n FROM mine) AS n,1+COUNT(*) FILTER(WHERE n>(SELECT n FROM mine)) AS rank FROM counts''',(start,today,member_ids,member_ids,start,today,user_id))).fetchone()
            ranks.append([int(row['rank']) if row['n'] and (member_ids is None or user_id in member_ids) else None,int(row['n'] or 0)])
        rank=await (await db.execute("SELECT 1+COUNT(*) FROM user_message_stats s LEFT JOIN admin_user_edits e USING(user_id) WHERE GREATEST(0,s.total_count+COALESCE(e.xp_offset,0))>? AND (?::text[] IS NULL OR s.user_id=ANY(?::text[]))",(experience,member_ids,member_ids))).fetchone()
        leaders=await (await db.execute("""WITH scores AS (SELECT s.user_id,COALESCE(u.display_name,'이름 미확인') name,GREATEST(0,s.total_count+COALESCE(e.xp_offset,0)) total_count FROM user_message_stats s LEFT JOIN users u USING(user_id) LEFT JOIN admin_user_edits e USING(user_id) WHERE (?::text[] IS NULL OR s.user_id=ANY(?::text[]))) SELECT name,total_count,RANK() OVER(ORDER BY total_count DESC) rank FROM scores WHERE total_count>0 ORDER BY total_count DESC,user_id LIMIT 10""",(member_ids,member_ids))).fetchall()
        nearby=await (await db.execute("""WITH scores AS (SELECT s.user_id,COALESCE(u.display_name,'이름 미확인') name,GREATEST(0,s.total_count+COALESCE(e.xp_offset,0)) total_count FROM user_message_stats s LEFT JOIN users u USING(user_id) LEFT JOIN admin_user_edits e USING(user_id) WHERE (?::text[] IS NULL OR s.user_id=ANY(?::text[]))), ranked AS (SELECT *,RANK() OVER(ORDER BY total_count DESC) rank,ROW_NUMBER() OVER(ORDER BY total_count DESC,user_id) pos FROM scores WHERE total_count>0) SELECT name,total_count,rank,user_id=? AS mine FROM ranked WHERE pos BETWEEN (SELECT pos-2 FROM ranked WHERE user_id=?) AND (SELECT pos+2 FROM ranked WHERE user_id=?) ORDER BY pos""",(member_ids,member_ids,user_id,user_id,user_id))).fetchall()
        start=datetime.combine(today,time.min,tzinfo=now.tzinfo)
        from datetime import timezone
        raw=await (await db.execute("SELECT COUNT(*) FROM messages WHERE chat_id=? AND user_id=? AND created_at>=? AND created_at<?",(room[0],user_id,start.astimezone(timezone.utc).isoformat(),(start+timedelta(days=1)).astimezone(timezone.utc).isoformat()))).fetchone()
    days={r[0]:int(r[1]) for r in rows}; level,xp,need=progress(experience); current,best=streaks(days,today)
    weeks={}; months={}; milestones=[]; running=0; next_level=5; target=sum(required(i) for i in range(1,5))
    for day,n in days.items():
        w=day-timedelta(days=day.weekday()); weeks[w]=weeks.get(w,0)+n; m=day.strftime('%Y-%m'); months[m]=months.get(m,0)+n; running+=n
        while running>=target:
            milestones.append([next_level,day.isoformat()]); target+=sum(required(i) for i in range(next_level,next_level+5)); next_level+=5
    seconds=max(0,int((datetime.combine(today+timedelta(days=1),time.min,tzinfo=now.tzinfo)-now).total_seconds()))
    return dict(name=name or '내 정보',total=experience,chat_total=total,level=level,xp=xp,need=need,rank=int(rank[0]) if experience and (member_ids is None or user_id in member_ids) else None,ranks=ranks,today=today.isoformat(),days={d.isoformat():n for d,n in days.items()},current=current,best=best,active=sum(n>0 for n in days.values()),peak=max(days.values(),default=0),peak_week=max(weeks.values(),default=0),months=list(months.items())[-6:],milestones=milestones[-5:] if running==experience and not adjustment else [],threshold=threshold,seconds=seconds,communication_count=int(raw[0]),nearby=[dict(r) for r in nearby],leaders=[dict(r) for r in leaders])

def lines(command,p):
    n=p.get('communication_count',p['ranks'][0][1]); t=p['threshold']; rank=lambda r: f'{r}위' if r else '기록 없음'
    if command=='/레벨순위': return ['레벨 순위',*[f"{r['rank']}위 {r['name']} · Lv. {progress(r['total_count'])[0]} · {r['total_count']:,} EXP" for r in p['leaders']]]
    if command=='/내소통': return ['나의 소통 현황',f'오늘 소통 메시지 {n:,}개',f'일일 기준 {t:,}개 · '+('달성 완료' if n>=t else f'{t-n:,}개 남음') if t is not None else '소통 기준 적용 대상 아님',f"마감까지 {p['seconds']//3600}시간 {p['seconds']//60%60}분"]
    if command=='/내순위': return ['나의 활동 순위',*[f'{label} · {rank(r)} · {n:,}개' for label,(r,n) in zip(('오늘','이번 주','최근 30일'),p['ranks'])],f"전체 레벨 · {rank(p['rank'])}"]
    if command=='/내기록': return ['나의 활동 기록',f"최고 일일 {p['peak']:,}개",f"최고 주간 {p['peak_week']:,}개",f"최장 연속 {p['best']}일",f"현재 연속 {p['current']}일"]
    return [p['name'],f"Lv. {p['level']} · {p['xp']:,} / {p['need']:,} EXP",f"다음 레벨까지 {p['need']-p['xp']:,} EXP",f"누적 {p['total']:,} EXP",f"전체 레벨 순위 {rank(p['rank'])}",f"활동 {p['active']}일 · 연속 {p['current']}일"]


# personal_handler
"""Personal command dispatch, independent of webhook routing."""
async def personal_response(command, user_id, threshold, display_name, member_ids=None):
    from .image_reports import message, payload
    data = await snapshot(user_id, threshold, display_name, member_ids) if user_id else None
    if data is None:
        return '본방 또는 사용자 정보가 확인되지 않았어요.', None
    if command in {'/레벨', '/레벨순위'}:
        return '\n'.join(lines(command, data)), None
    return None, await message(payload('personal', command, data))
