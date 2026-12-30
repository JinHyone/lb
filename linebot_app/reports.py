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
from .analysis_metrics import activity_streak
from collections import Counter
TZ=ZoneInfo(settings.timezone)
log=logging.getLogger(__name__)
def today(): return datetime.now(TZ).date()
def stamp(day): return datetime.combine(day,datetime.min.time(),TZ).astimezone(timezone.utc).isoformat()
async def rows(db,sql,*args): return await (await db.execute(sql,args)).fetchall()
async def meta(db,key):
    r=await (await db.execute('SELECT value FROM bot_metadata WHERE key=?',(key,))).fetchone(); return r[0] if r else None
async def put(db,key,value): await db.execute('INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,value))
async def buckets(db, chat, start=None, end=None, *, user=None, hourly=False, through=None):
    """Return counts keyed by (user, local day, hour) and last activity.

    Old messages have no Python classification. Stream just those rows under
    the same snapshot, so updates to the flags cannot double-count messages.
    """
    counts = Counter()
    last = None
    args = [chat]
    where = ["chat_id=$1", "user_id IS NOT NULL", "message_type='text'"]
    for column, op, value in (
        ('created_at', '>=', stamp(start) if start else None),
        ('created_at', '<', stamp(end) if end else None),
        ('created_at', '<=', through.astimezone(timezone.utc).isoformat() if through else None),
        ('user_id', '=', user),
    ):
        if value is not None:
            args.append(value)
            where.append(f'{column}{op}${len(args)}')
    predicate = ' AND '.join(where)
    local = f'(created_at::timestamptz AT TIME ZONE ${len(args)+1})'
    hour = f'extract(hour from {local})::int' if hourly else '0::int'
    member = 'NULL::text' if hourly else 'user_id'
    async with db.conn.transaction(isolation='repeatable_read', readonly=True):
        grouped = await db.conn.fetch(f"""
            SELECT {member}, {local}::date, {hour}, count(*), max(created_at)
            FROM messages WHERE {predicate} AND report_countable IS TRUE
            GROUP BY 1,2,3""", *args, settings.timezone)
        for uid, day, h, n, value in grouped:
            counts[uid, day, h] += n
            last = max(last or value, value)
        async for uid, value, text in db.conn.cursor(f"""
            SELECT user_id,created_at,message_text FROM messages
            WHERE {predicate} AND report_countable IS NULL""", *args, prefetch=256):
            if is_countable_message('text', text):
                t = datetime.fromisoformat(value).astimezone(TZ)
                counts[None if hourly else uid, t.date(), t.hour if hourly else 0] += 1
                last = max(last or value, value)
    return counts, datetime.fromisoformat(last).astimezone(TZ) if last else None


def by_day(counts):
    result = Counter()
    for (_, day, _), n in counts.items():
        result[day] += n
    return result


def by_user(counts):
    result = Counter()
    for (uid, _, _), n in counts.items():
        result[uid] += n
    return result


async def cohort_retention(db, chat, start, end, now):
    # Only query the seven-day windows of new users, never the entire room again.
    joins = await rows(db, """SELECT user_id,MIN(occurred_at) AS joined FROM membership_events
        WHERE chat_id=? AND event_type='joined' GROUP BY user_id
        HAVING MIN(occurred_at)>=? AND MIN(occurred_at)<?""", chat, stamp(start), stamp(end))
    windows = []
    for uid, joined in joins:
        begin = datetime.fromisoformat(joined).astimezone(TZ)
        finish = begin + timedelta(days=7)
        if finish <= now:
            windows.append((uid, begin.astimezone(timezone.utc).isoformat(), finish.astimezone(timezone.utc).isoformat()))
    if not windows:
        return 0, 0
    active = set()
    async with db.conn.transaction(readonly=True):
        async for uid, valid, text in db.conn.cursor("""
            SELECT j.uid, m.report_countable,
                CASE WHEN m.report_countable IS NULL THEN m.message_text END
            FROM unnest($2::text[],$3::text[],$4::text[]) AS j(uid,lo,hi)
            JOIN LATERAL (
                (SELECT report_countable,NULL::text AS message_text FROM messages
                 WHERE chat_id=$1 AND user_id=j.uid AND created_at>=j.lo AND created_at<j.hi
                   AND report_countable IS TRUE LIMIT 1)
                UNION ALL
                SELECT report_countable,message_text FROM messages
                 WHERE chat_id=$1 AND user_id=j.uid AND created_at>=j.lo AND created_at<j.hi
                   AND message_type='text' AND report_countable IS NULL
            ) m ON true""", chat, *zip(*windows), prefetch=128):
            if valid or is_countable_message('text', text):
                active.add(uid)
    return len(active), len(windows)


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
        data,last=await buckets(db,chat,user=user)
        daily_counts=by_day(data)
        membership=await rows(db,'SELECT event_type,occurred_at FROM membership_events WHERE chat_id=? AND user_id=? ORDER BY occurred_at',chat,user)
        warnings=await rows(db,'SELECT COUNT(*) AS n FROM moderation_warnings WHERE chat_id=? AND target_id=?',chat,user)
        changes=await rows(db,'SELECT COUNT(*) AS n FROM nickname_history WHERE user_id=?',user)
    daily=[((start+timedelta(days=i)).strftime('%m/%d'),daily_counts[start+timedelta(days=i)]) for i in range(7)]
    first=next((r['occurred_at'] for r in membership if r['event_type']=='joined'),None)
    metrics=[('오늘 채팅',f'{daily[-1][1]:,}개'),('기록된 채팅',f'{data.total():,}개'),('최근 7일',f'{sum(v for _,v in daily):,}개'),('하루 평균',f'{sum(v for _,v in daily)/7:.1f}개'),('마지막 활동',last.strftime('%m/%d %H:%M') if last else '기록 없음'),('경고 횟수',warnings[0]['n']),('본방 입장',sum(r['event_type']=='joined' for r in membership)),('본방 퇴장',sum(r['event_type']=='left' for r in membership)),('닉네임 변경',changes[0]['n']),('본방 최초 입장',datetime.fromisoformat(first).astimezone(TZ).strftime('%Y.%m.%d') if first else '기록 없음')]
    return images.payload("profile",name,metrics,daily,room_name=room_name, active_days=sum(v>0 for _,v in daily), streak=activity_streak(daily_counts,end))
async def history(user,name):
    async with db_connect() as db: data=await rows(db,'SELECT old_name,new_name,changed_at FROM nickname_history WHERE user_id=? ORDER BY id DESC LIMIT 15',user)
    return images.payload("history",name,[dict(r,changed_at=datetime.fromisoformat(r['changed_at']).astimezone(TZ).strftime('%Y.%m.%d %H:%M')) for r in data])
async def activity(chat,name,days):
    async with db_connect() as db:
        data, _ = await buckets(db,chat,today()-timedelta(days=days-1),today()+timedelta(days=1),hourly=True)
    heat=[[0]*8 for _ in range(7)]
    hourly=[[0]*24 for _ in range(7)]
    for (_,day,h), n in data.items():
        heat[day.weekday()][h//3]+=n
        hourly[day.weekday()][h]+=n
    return images.payload("activity",name,days,[sum(r[i] for r in heat) for i in range(8)],heat,hourly=hourly)


async def weekly(chat,name,period="last",member_ids=None):
    now = datetime.now(TZ)
    end=today()-timedelta(days=today().weekday()); start=end-timedelta(days=7)
    if period=="current": start=end; end=today()+timedelta(days=1)
    elif period=="month": end=today()+timedelta(days=1); start=end-timedelta(days=30)
    span=(end-start).days
    shift = timedelta(days=7 if period=="current" else span)
    async with db_connect() as db:
        data, _ = await buckets(db,chat,start,end)
        previous, _ = await buckets(db,chat,start-shift,end-shift,through=now-shift if period=="current" else None)
        membership=await rows(db,'SELECT event_type,COUNT(*) AS n FROM membership_events WHERE chat_id=? AND occurred_at>=? AND occurred_at<? GROUP BY event_type',chat,stamp(start),stamp(end))
        warnings=await rows(db,'SELECT COUNT(*) AS n FROM moderation_warnings WHERE chat_id=? AND created_at>=? AND created_at<?',chat,stamp(start),stamp(end))
        retained,eligible=await cohort_retention(db,chat,start,end,now)
        counts, old = by_user(data), by_user(previous)
        allowed = None if member_ids is None else set(member_ids)
        ranked = {u:n for u,n in counts.items() if allowed is None or u in allowed}
        past = {u:n for u,n in old.items() if allowed is None or u in allowed}
        top = sorted(ranked, key=lambda u: (-ranked[u],u))[:5]
        names = dict(await db.conn.fetch('SELECT user_id,display_name FROM users WHERE user_id=ANY($1::text[])',top)) if top else {}
    changes = [sum(v>past[u] for v in past.values()) - sum(v>ranked[u] for v in ranked.values())
               if u in past else None for u in top]
    events = dict(membership)
    step = 5 if span>7 else 1

    def series(source, first):
        daily = by_day(source)
        return [sum(daily[first+timedelta(days=j)] for j in range(i,min(i+step,span)))
                for i in range(0,span,step)]

    daily = [((start+timedelta(days=i*step)).strftime('%m/%d'),n) for i,n in enumerate(series(data,start))]
    return images.payload("weekly",name,f'{start} ~ {end-timedelta(days=1)}',
        counts.total(),old.total(),len(counts),daily,[(names.get(u) or '이름 미확인',ranked[u]) for u in top],
        events.get('joined',0),events.get('left',0),warnings[0]['n'],previous_days=series(previous,start-shift),
        span=span,rank_changes=changes,retention=(retained,eligible),previous_users=len(old),
        concentration=sum(n for _,n in counts.most_common(max(1,(len(counts)+9)//10)))/max(1,counts.total()),
        title={'last':'주간 활동 분석','current':'이번 주 활동 분석','month':'최근 30일 활동 분석'}[period])
async def message(payload):
    return await images.message(payload)
async def weekly_loop(api):
    from linebot.v3.messaging import PushMessageRequest
    sent_date = None
    while True:
        try:
            now=datetime.now(TZ)
            if now.weekday()==0 and sent_date != now.date():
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
                        sent_date = now.date()
                elif chat and destination and enabled=='true':
                    sent_date = now.date()
        except asyncio.CancelledError: raise
        except Exception: log.exception('주간 분석 발송 실패')
        now = datetime.now(TZ)
        if now.weekday() == 0 and sent_date != now.date():
            delay = 3600
        else:
            days = 7 - now.weekday()
            next_monday = datetime.combine(now.date() + timedelta(days=days), datetime.min.time(), TZ)
            delay = max(60, (next_monday.timestamp() - now.timestamp()))
        await asyncio.sleep(delay)
