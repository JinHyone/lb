"""Reports use the existing countable-message filter and retained room history."""
import asyncio, logging
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from .config import settings
from .database import db_connect
from .line_utils import is_countable_message
from .line_utils import iso_now
from .services import group_name_for, verified_members
from . import image_reports as images
from .analysis_metrics import ranking_changes, activity_streak, retention
TZ=ZoneInfo(settings.timezone)
log=logging.getLogger(__name__)
def today(): return datetime.now(TZ).date()
def stamp(day): return datetime.combine(day,datetime.min.time(),TZ).astimezone(timezone.utc).isoformat()
async def rows(db,sql,*args): return await (await db.execute(sql,args)).fetchall()
async def meta(db,key):
    r=await (await db.execute('SELECT value FROM bot_metadata WHERE key=?',(key,))).fetchone(); return r[0] if r else None
async def put(db,key,value): await db.execute('INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,value))
async def messages(db,chat,start=None,end=None,user=None):
    sql='SELECT m.user_id,m.created_at,m.message_text,m.message_type,u.display_name FROM messages m LEFT JOIN users u ON u.user_id=m.user_id WHERE m.chat_id=? AND m.user_id IS NOT NULL'; args=[chat]
    for clause,value in [(' AND m.created_at>=?',stamp(start) if start else None),(' AND m.created_at<?',stamp(end) if end else None),(' AND m.user_id=?',user)]:
        if value is not None: sql+=clause; args.append(value)
    return [(r,datetime.fromisoformat(r['created_at']).astimezone(TZ)) for r in await rows(db,sql,*args) if is_countable_message(r['message_type'],r['message_text'])]
async def save_name(db,user,name):
    # Lock per user so concurrent group events cannot duplicate a transition.
    async with db.conn.transaction():
        old=await db.conn.fetchrow('SELECT display_name FROM users WHERE user_id=$1 FOR UPDATE',user)
        now=iso_now()
        if old and old['display_name'] and old['display_name']!=name:
            await db.execute('INSERT INTO nickname_history(user_id,old_name,new_name,changed_at) VALUES(?,?,?,?)',(user,old['display_name'],name,now))
        await db.execute('INSERT INTO users(user_id,first_seen,last_seen,display_name,display_name_updated_at) VALUES(?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET display_name=excluded.display_name,display_name_updated_at=excluded.display_name_updated_at',(user,now,now,name,now))
async def profile(chat,user,name,room_name="본방"):
    end=today(); start=end-timedelta(days=6)
    async with db_connect() as db:
        data=await messages(db,chat,user=user)
        membership=await rows(db,'SELECT event_type,occurred_at FROM membership_events WHERE chat_id=? AND user_id=? ORDER BY occurred_at',chat,user)
        warnings=await rows(db,'SELECT COUNT(*) AS n FROM moderation_warnings WHERE chat_id=? AND target_id=?',chat,user)
        changes=await rows(db,'SELECT COUNT(*) AS n FROM nickname_history WHERE user_id=?',user)
    daily=[((start+timedelta(days=i)).strftime('%m/%d'),sum(t.date()==start+timedelta(days=i) for _,t in data)) for i in range(7)]
    first=next((r['occurred_at'] for r in membership if r['event_type']=='joined'),None)
    last=max((t for _,t in data),default=None)
    metrics=[('오늘 채팅',f'{daily[-1][1]:,}개'),('기록된 채팅',f'{len(data):,}개'),('최근 7일',f'{sum(v for _,v in daily):,}개'),('하루 평균',f'{sum(v for _,v in daily)/7:.1f}개'),('마지막 활동',last.strftime('%m/%d %H:%M') if last else '기록 없음'),('경고 횟수',warnings[0]['n']),('본방 입장',sum(r['event_type']=='joined' for r in membership)),('본방 퇴장',sum(r['event_type']=='left' for r in membership)),('닉네임 변경',changes[0]['n']),('본방 최초 입장',datetime.fromisoformat(first).astimezone(TZ).strftime('%Y.%m.%d') if first else '기록 없음')]
    return images.payload("profile",name,metrics,daily,room_name=room_name, active_days=sum(v>0 for _,v in daily), streak=activity_streak((t.date() for _,t in data),end))
async def history(user,name):
    async with db_connect() as db: data=await rows(db,'SELECT old_name,new_name,changed_at FROM nickname_history WHERE user_id=? ORDER BY id DESC LIMIT 15',user)
    return images.payload("history",name,[dict(r,changed_at=datetime.fromisoformat(r['changed_at']).astimezone(TZ).strftime('%Y.%m.%d %H:%M')) for r in data])
async def activity(chat,name,days):
    async with db_connect() as db: data=await messages(db,chat,today()-timedelta(days=days-1),today()+timedelta(days=1))
    heat=[[0]*8 for _ in range(7)]
    hourly=[[0]*24 for _ in range(7)]
    for _,t in data:
        heat[t.weekday()][t.hour//3]+=1
        hourly[t.weekday()][t.hour]+=1
    return images.payload("activity",name,days,[sum(r[i] for r in heat) for i in range(8)],heat,hourly=hourly)
async def weekly(chat,name,period="last",member_ids=None):
    from collections import Counter
    end=today()-timedelta(days=today().weekday()); start=end-timedelta(days=7)
    if period=="current": start=end; end=today()+timedelta(days=1)
    elif period=="month": end=today()+timedelta(days=1); start=end-timedelta(days=30)
    span=(end-start).days
    async with db_connect() as db:
        data=await messages(db,chat,start,end)
        if period=="current":
            now=datetime.now(TZ); cutoff=now-timedelta(days=7)
            previous=[(r,t) for r,t in await messages(db,chat,start-timedelta(days=7),end-timedelta(days=7)) if t<=cutoff]
        else: previous=await messages(db,chat,start-timedelta(days=span),start)
        membership=await rows(db,'SELECT event_type,COUNT(*) AS n FROM membership_events WHERE chat_id=? AND occurred_at>=? AND occurred_at<? GROUP BY event_type',chat,stamp(start),stamp(end))
        warnings=await rows(db,'SELECT COUNT(*) AS n FROM moderation_warnings WHERE chat_id=? AND created_at>=? AND created_at<?',chat,stamp(start),stamp(end))
        # Cohort: first recorded joins in this period, with a completed observation window.
        cohort=await rows(db,"SELECT user_id,MIN(occurred_at) AS joined FROM membership_events WHERE chat_id=? AND event_type='joined' GROUP BY user_id HAVING MIN(occurred_at)>=? AND MIN(occurred_at)<?",chat,stamp(start),stamp(end))
        cohort_data=await messages(db,chat,start,end+timedelta(days=7))
    retained,eligible=retention([(r['user_id'],datetime.fromisoformat(r['joined']).astimezone(TZ)) for r in cohort],[(r['user_id'],t) for r,t in cohort_data],datetime.now(TZ))
    allowed = None if member_ids is None else set(member_ids)
    ranked_data = [x for x in data if allowed is None or x[0]["user_id"] in allowed]
    ranked_previous = [x for x in previous if allowed is None or x[0]["user_id"] in allowed]
    changes=ranking_changes(ranked_data,ranked_previous)
    ranked_counts=Counter(r["user_id"] for r,_ in ranked_data)
    step=5 if span>7 else 1
    previous_start=start-timedelta(days=span if period!="current" else 7)
    previous_days=[sum(previous_start+timedelta(days=i)<=t.date()<previous_start+timedelta(days=min(i+step,span)) for _,t in previous) for i in range(0,span,step)]
    counts=Counter(r['user_id'] for r,_ in data); names={r['user_id']:r['display_name'] or '이름 미확인' for r,_ in data}; events={r['event_type']:r['n'] for r in membership}
    return images.payload("weekly",name,f'{start} ~ {end-timedelta(days=1)}',len(data),len(previous),len(counts),[((start+timedelta(days=i)).strftime('%m/%d'),sum(start+timedelta(days=i)<=t.date()<start+timedelta(days=min(i+step,span)) for _,t in data)) for step in [5 if span>7 else 1] for i in range(0,span,step)],[(names[u],n) for u,n in ranked_counts.most_common(5)],events.get('joined',0),events.get('left',0),warnings[0]['n'],previous_days=previous_days, span=span, rank_changes=[changes[u] for u,_ in ranked_counts.most_common(5)], retention=(retained,eligible), previous_users=len({r['user_id'] for r,_ in previous}), concentration=sum(n for _,n in counts.most_common(max(1,(len(counts)+9)//10)))/max(1,len(data)), title={'last':'주간 활동 분석','current':'이번 주 활동 분석','month':'최근 30일 활동 분석'}[period])
async def message(payload):
    return await images.message(payload)
async def weekly_loop(api):
    from linebot.v3.messaging import PushMessageRequest
    while True:
        try:
            now=datetime.now(TZ)
            if now.weekday()==0:
                async with db_connect() as db:
                    chat=await meta(db,'main_stats_room'); destination=await meta(db,'admin_report_room'); enabled=await meta(db,'weekly_enabled'); key=f'weekly_sent:{now.date()}:{chat}'
                    if chat and destination and enabled=='true' and not await meta(db,key):
                        # Claim before sending to avoid duplicate pushes across workers/restarts.
                        claim=await db.execute('INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT DO NOTHING RETURNING key',(key,'claimed'))
                        claimed=bool(await claim.fetchone())
                    else:
                        claimed=False
                if claimed:
                    try:
                        name=await group_name_for(chat,api) or '본방'
                        await api.push_message(PushMessageRequest(to=destination.split(':',1)[1],messages=[await message(await weekly(chat,name,member_ids=await verified_members(api,chat)))]))
                    except Exception:
                        async with db_connect() as db:
                            await db.execute('DELETE FROM bot_metadata WHERE key=?',(key,))
                        raise
                    async with db_connect() as db:
                        await put(db,key,'sent')
        except asyncio.CancelledError: raise
        except Exception: log.exception('주간 분석 발송 실패')
        await asyncio.sleep(60)
