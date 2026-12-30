
from __future__ import annotations
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from .config import settings
from .database import db_connect
from .line_utils import iso_now, utc_now
from .line_utils import is_countable_message
import json
import time
import logging
from .line_utils import field
from .line_client import retry_read
from datetime import datetime, timezone
from fastapi import HTTPException





async def _increment_message_stats(db, message_id: int, user_id: str, created_at: str):
    # PostgreSQL DATE 컬럼에는 ISO 문자열이 아닌 datetime.date 객체를 전달한다.
    local_date = datetime.fromisoformat(created_at.replace("Z", "+00:00")).astimezone(
        ZoneInfo(settings.timezone)
    ).date()
    inserted = await db.execute(
        "INSERT INTO counted_messages(message_id,user_id,local_date) VALUES(?,?,?) ON CONFLICT(message_id) DO NOTHING RETURNING message_id",
        (message_id, user_id, local_date),
    )
    if not await inserted.fetchone():
        return
    await db.execute(
        """INSERT INTO user_message_stats(user_id,total_count) VALUES(?,1)
           ON CONFLICT(user_id) DO UPDATE SET total_count=user_message_stats.total_count+1""",
        (user_id,),
    )
    await db.execute(
        """INSERT INTO daily_user_message_stats(user_id,activity_date,message_count) VALUES(?,?,1)
           ON CONFLICT(user_id,activity_date) DO UPDATE
           SET message_count=daily_user_message_stats.message_count+1""",
        (user_id, local_date),
    )


async def record_event(
    event_id, user_id, chat_id, message_type, message_text, targets, unresolved,
    line_message_id=None, quoted_message_id=None, all_mentioned=False,
):
    """Store a message and create notifications for personal mentions, replies and @all."""
    now = iso_now()
    async with db_connect() as db:
        await db.execute("BEGIN")
        try:
            if line_message_id:
                from .unsend import lock_message
                await lock_message(db, chat_id, line_message_id)
                unsent = await (await db.execute(
                    "SELECT 1 FROM unsent_messages WHERE chat_id=? AND line_message_id=?",
                    (chat_id, str(line_message_id)),
                )).fetchone()
                if unsent:
                    await db.rollback()
                    return None
            if event_id:
                cur = await db.execute(
                    "INSERT OR IGNORE INTO processed_events(event_id, processed_at) VALUES (?, ?)",
                    (event_id, now),
                )
                if cur.rowcount == 0:
                    await db.rollback()
                    return None
            if line_message_id:
                claim = await db.execute(
                    "INSERT INTO processed_message_ids(message_id) VALUES(?) ON CONFLICT DO NOTHING RETURNING message_id",
                    (str(line_message_id),),
                )
                if not await claim.fetchone():
                    await db.rollback()
                    return None
            is_new = False
            if user_id:
                cur = await db.execute("SELECT 1 FROM users WHERE user_id=?", (user_id,))
                is_new = await cur.fetchone() is None
                await db.execute(
                    """INSERT INTO users(user_id, first_seen, last_seen, message_count)
                       VALUES (?, ?, ?, 1)
                       ON CONFLICT(user_id) DO UPDATE SET
                         last_seen=excluded.last_seen,
                         message_count=users.message_count+1""",
                    (user_id, now, now),
                )
            message_row = await (await db.execute(
                """INSERT INTO messages(event_id,line_message_id,user_id,chat_id,message_type,message_text,created_at)
                   VALUES(?,?,?,?,?,?,?) RETURNING id""",
                (event_id, line_message_id, user_id, chat_id, message_type, message_text, now),
            )).fetchone()
            if message_type in ("image", "video", "audio") and line_message_id:
                await db.execute("INSERT INTO message_media(message_id) VALUES(?)", (message_row["id"],))
            if user_id and is_countable_message(message_type, message_text):
                main_room = await (await db.execute(
                    "SELECT value FROM bot_metadata WHERE key=?", ("main_stats_room",)
                )).fetchone()
                if main_room and main_room["value"] == chat_id:
                    await _increment_message_stats(db, message_row["id"], user_id, now)
            if settings.mention_notifications_enabled and message_type == "text" and user_id and message_text:
                # 개인 멘션
                for target_id in targets:
                    if target_id == user_id:
                        continue
                    await db.execute(
                        """INSERT INTO mentions(event_id,chat_id,sender_id,target_id,notification_type,original_text,created_at,status)
                           VALUES(?,?,?,?, 'mention', ?,?,'pending')""",
                        (event_id, chat_id, user_id, target_id, message_text, now),
                    )

                # 답장: 인용된 LINE 메시지 ID로 원 작성자를 찾아 알림을 만든다.
                if quoted_message_id:
                    quoted = await (await db.execute(
                        "SELECT user_id FROM messages WHERE chat_id=? AND line_message_id=? LIMIT 1",
                        (chat_id, str(quoted_message_id)),
                    )).fetchone()
                    reply_target = quoted["user_id"] if quoted else None
                    if reply_target and reply_target != user_id and reply_target not in targets:
                        await db.execute(
                            """INSERT INTO mentions(event_id,chat_id,sender_id,target_id,notification_type,original_text,created_at,status)
                               VALUES(?,?,?,?, 'reply', ?,?,'pending')""",
                            (event_id, chat_id, user_id, reply_target, message_text, now),
                        )

                # @all은 이 대화방에서 이전에 메시지를 보낸 사용자 각각에게 알림을 만든다.
                # LINE은 전체 참여자 명단을 항상 제공하지 않으므로, 봇이 관측한 참여자만 대상이 된다.
                if all_mentioned:
                    participants = await (await db.execute(
                        "SELECT DISTINCT user_id FROM messages WHERE chat_id=? AND user_id IS NOT NULL",
                        (chat_id,),
                    )).fetchall()
                    already_notified = set(targets)
                    if quoted_message_id:
                        # 위에서 답장 알림이 만들어졌더라도 @all은 중복 알림을 피한다.
                        quoted = await (await db.execute(
                            "SELECT user_id FROM messages WHERE chat_id=? AND line_message_id=? LIMIT 1",
                            (chat_id, str(quoted_message_id)),
                        )).fetchone()
                        if quoted and quoted["user_id"]:
                            already_notified.add(quoted["user_id"])
                    for participant in participants:
                        target_id = participant["user_id"]
                        if target_id == user_id or target_id in already_notified:
                            continue
                        await db.execute(
                            """INSERT INTO mentions(event_id,chat_id,sender_id,target_id,notification_type,original_text,created_at,status)
                               VALUES(?,?,?,?, 'all_mention', ?,?,'pending')""",
                            (event_id, chat_id, user_id, target_id, message_text, now),
                        )
                if unresolved:
                    await db.execute(
                        """INSERT INTO mentions(event_id,chat_id,sender_id,target_id,notification_type,original_text,created_at,status)
                           VALUES(?,?,?,NULL,'unresolved',?,?,'unresolved')""",
                        (event_id, chat_id, user_id, message_text, now),
                    )
            await db.commit()
            if message_type in ("image", "video", "audio") and line_message_id:
                from .chat_media import notify_media_available
                notify_media_available()
            return {"is_new_user": is_new, "created_at": now}
        except BaseException:
            await db.rollback()
            raise


async def record_membership_event(event_id: str | None, chat_id: str, user_id: str,
                                  event_type: str, occurred_at: str,
                                  chat_name: str | None = None) -> bool:
    """Insert a membership event once, retaining the room label for global history."""
    async with db_connect() as db:
        cursor = await db.execute(
            """INSERT INTO membership_events(
                   event_id,chat_id,user_id,event_type,occurred_at,chat_name
               ) VALUES(?,?,?,?,?,?)
               ON CONFLICT (event_id,user_id,event_type)
               WHERE event_id IS NOT NULL DO NOTHING
               RETURNING id""",
            (event_id, chat_id, user_id, event_type, occurred_at, chat_name),
        )
        await db.commit()
    return cursor.rowcount > 0


async def membership_history(chat_id: str | None = None, user_id: str | None = None, limit: int = 30):
    """Return membership events, optionally filtered by room or user."""
    async with db_connect() as db:
        if user_id:
            rows = await (await db.execute(
                """SELECT user_id,event_type,occurred_at,chat_id,chat_name
                   FROM membership_events WHERE user_id=?
                   ORDER BY occurred_at DESC,id DESC LIMIT ?""",
                (user_id, limit),
            )).fetchall()
            first = await (await db.execute(
                """SELECT MIN(occurred_at) AS first_join FROM membership_events
                   WHERE user_id=? AND event_type='joined'""",
                (user_id,),
            )).fetchone()
            last = await (await db.execute(
                """SELECT MAX(occurred_at) AS last_left FROM membership_events
                   WHERE user_id=? AND event_type='left'""",
                (user_id,),
            )).fetchone()
            return rows, (first["first_join"] if first else None), (last["last_left"] if last else None)
        if chat_id is not None:
            rows = await (await db.execute(
                """SELECT user_id,event_type,occurred_at,chat_id,chat_name
                   FROM membership_events WHERE chat_id=?
                   ORDER BY occurred_at DESC,id DESC LIMIT ?""",
                (chat_id, limit),
            )).fetchall()
            return rows, None, None
        rows = await (await db.execute(
            """SELECT user_id,event_type,occurred_at,chat_id,chat_name
               FROM membership_events ORDER BY occurred_at DESC,id DESC LIMIT ?""",
            (limit,),
        )).fetchall()
        return rows, None, None


async def claim_pending_mentions(chat_id: str, target_id: str, limit: int):
    """Atomically reserve a batch so concurrent webhook handlers don't both send it."""
    token = os.urandom(16).hex()
    now = iso_now()
    stale_before = (utc_now() - timedelta(minutes=3)).isoformat()
    async with db_connect() as db:
        await db.execute("BEGIN")
        try:
            # Recover claims stranded by a crashed worker. This is at-least-once, not exactly-once.
            await db.execute(
                """UPDATE mentions SET status='pending', processing_token=NULL, processing_since=NULL
                   WHERE status='processing' AND processing_since < ?
                     AND chat_id=? AND target_id=?""",
                (stale_before, chat_id, target_id),
            )
            rows = await (await db.execute(
                """SELECT id,sender_id,notification_type,original_text,created_at FROM mentions
                   WHERE chat_id=? AND target_id=? AND status='pending'
                   ORDER BY id LIMIT ? FOR UPDATE SKIP LOCKED""",
                (chat_id, target_id, limit),
            )).fetchall()
            ids = [r["id"] for r in rows]
            if ids:
                marks = ",".join("?" for _ in ids)
                await db.execute(
                    f"""UPDATE mentions SET status='processing', processing_token=?, processing_since=?
                        WHERE id IN ({marks}) AND status='pending'""",
                    (token, now, *ids),
                )
            await db.commit()
            return token, rows
        except Exception:
            await db.rollback()
            raise


async def finish_claim(mention_ids, token, delivered: bool):
    if not mention_ids:
        return
    marks = ",".join("?" for _ in mention_ids)
    if delivered:
        sql = f"""UPDATE mentions SET status='delivered', delivered_at=?, processing_token=NULL, processing_since=NULL
                   WHERE id IN ({marks}) AND status='processing' AND processing_token=?"""
        params = (iso_now(), *mention_ids, token)
    else:
        sql = f"""UPDATE mentions SET status='pending', processing_token=NULL, processing_since=NULL
                   WHERE id IN ({marks}) AND status='processing' AND processing_token=?"""
        params = (*mention_ids, token)
    async with db_connect() as db:
        await db.execute(sql, params)
        await db.commit()


async def statistics(chat_id: str | None = None, day_offset: int = 0, member_ids=None):
    """본방에서 누적 집계한 통계 테이블만 조회한다."""
    local_today = datetime.now(ZoneInfo(settings.timezone)).date()
    selected_date = local_today - timedelta(days=day_offset)
    async with db_connect() as db:
        aggregate = await (await db.execute(
            """SELECT
                   COALESCE((SELECT SUM(total_count) FROM user_message_stats),0) AS total,
                   COALESCE((SELECT SUM(message_count) FROM daily_user_message_stats WHERE activity_date=?),0) AS day_count,
                   (SELECT COUNT(*) FROM daily_user_message_stats WHERE activity_date=? AND message_count>0) AS users""",
            (selected_date,selected_date),
        )).fetchone()
        top = await (await db.execute(
            """SELECT user_id, message_count AS count FROM daily_user_message_stats
               WHERE activity_date=? AND message_count>0 AND (?::text[] IS NULL OR user_id=ANY(?::text[])) ORDER BY message_count DESC, user_id""",
            (selected_date,member_ids,member_ids),
        )).fetchall()
    return {"total": aggregate["total"], "day_count": aggregate["day_count"],
            "users": aggregate["users"], "top": top, "date": selected_date.isoformat(),
            "day_offset": day_offset}


async def set_main_stats_room(chat_id: str | None):
    """본방을 설정하고 해당 방의 기존 유효 메시지를 누적 통계에 한 번만 반영한다."""
    async with db_connect() as db:
        await db.execute("BEGIN")
        try:
            await db.conn.execute("SELECT pg_advisory_xact_lock(724907)")
            if not chat_id:
                await db.execute("DELETE FROM bot_metadata WHERE key=?", ("main_stats_room",))
                await db.commit()
                return 0
            initialized = await (await db.execute(
                "SELECT value FROM bot_metadata WHERE key=?", ("main_stats_initialized",)
            )).fetchone()
            await db.execute(
                """INSERT INTO bot_metadata(key,value) VALUES(?,?)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                ("main_stats_room", chat_id),
            )
            # 최초 설정 때만 선택한 방의 기존 기록을 가져온다.
            # 이후 본방을 바꿀 때는 비활성 기간의 채팅을 소급 집계하지 않는다.
            if not initialized:
                await db.execute(
                    """WITH inserted AS (
                     INSERT INTO counted_messages(message_id,user_id,local_date)
                     SELECT id,user_id,((created_at::timestamptz AT TIME ZONE ?)::date)
                     FROM messages
                     WHERE chat_id=? AND user_id IS NOT NULL AND message_type='text'
                       AND message_text IS NOT NULL
                       AND btrim(message_text)<>''
                       AND left(btrim(message_text),1)<>'/'
                       AND regexp_replace(btrim(message_text),'[[:space:][:punct:]]','','g')<>''
                       AND regexp_replace(btrim(message_text),'[[:space:][:punct:]]','','g')
                           !~ '^(ㅋ+|ㅎ+|ㅠ+|ㅜ+|ㅡ+|ㅇㅇ+|ㄴㄴ+|ㅇㅋ+|ㄱㄱ+|ㅊㅋ+|ㄴㅇㅅ+)$'
                     ON CONFLICT(message_id) DO NOTHING
                     RETURNING user_id,local_date
                   ), totals AS (
                     SELECT user_id,COUNT(*) AS n FROM inserted GROUP BY user_id
                   ), total_upsert AS (
                     INSERT INTO user_message_stats(user_id,total_count)
                     SELECT user_id,n FROM totals
                     ON CONFLICT(user_id) DO UPDATE
                       SET total_count=user_message_stats.total_count+EXCLUDED.total_count
                     RETURNING 1
                   ), daily AS (
                     SELECT user_id,local_date,COUNT(*) AS n FROM inserted GROUP BY user_id,local_date
                   )
                   INSERT INTO daily_user_message_stats(user_id,activity_date,message_count)
                   SELECT user_id,local_date,n FROM daily
                   ON CONFLICT(user_id,activity_date) DO UPDATE
                     SET message_count=daily_user_message_stats.message_count+EXCLUDED.message_count
                   RETURNING user_id""",
                    (settings.timezone, chat_id),
                )
                await db.execute(
                    "INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    ("main_stats_initialized", "true"),
                )
            row = await (await db.execute(
                "SELECT COUNT(*) AS n FROM counted_messages cm JOIN messages m ON m.id=cm.message_id WHERE m.chat_id=?",
                (chat_id,),
            )).fetchone()
            await db.commit()
            return int(row["n"] or 0)
        except Exception:
            await db.rollback()
            raise


async def warning_count(chat_id: str, target_id: str) -> int:
    async with db_connect() as db:
        row = await (await db.execute(
            "SELECT COUNT(*) AS n FROM moderation_warnings WHERE chat_id=? AND target_id=? AND active=TRUE",
            (chat_id, target_id),
        )).fetchone()
    return int(row["n"])


async def current_member_ids(chat_id, api):
    """LINE member listing is restricted on some accounts; never use partial pages."""
    kind, _, raw = chat_id.partition(":")
    method = getattr(api, {"group": "get_group_members_ids", "room": "get_room_members_ids"}.get(kind, ""), None)
    if method is None:
        return None
    # Cache capability on the client, not membership data.
    if getattr(api, "_neverland_listing_forbidden", False) is True:
        return None
    ids, seen, cursor = set(), set(), None
    try:
        while True:
            page = await retry_read(lambda: method(raw, start=cursor) if cursor else method(raw))
            members = field(page, "member_ids", "memberIds")
            if members is None:
                return None
            ids.update(members)
            cursor = field(page, "next")
            if not cursor:
                return sorted(ids)
            if cursor in seen:
                return None
            seen.add(cursor)
    except Exception as exc:
        if str(getattr(exc, "status", "")) == "403":
            try:
                setattr(api, "_neverland_listing_forbidden", True)
            except (AttributeError, TypeError):
                pass
            return None
        logging.getLogger("linebot").warning("LINE 멤버 목록 조회 실패", exc_info=True)
        return None


async def low_activity_users(chat_id: str, day_offset: int = 0, member_ids=None):
    """Only current main-room members; historical dates also require day-end evidence."""
    now = datetime.now(ZoneInfo(settings.timezone))
    selected_date = now.date() - timedelta(days=day_offset)
    local_start = datetime.combine(selected_date, datetime.min.time(), tzinfo=ZoneInfo(settings.timezone))
    start_utc = local_start.astimezone(timezone.utc).isoformat()
    end_utc = (local_start + timedelta(days=1)).astimezone(timezone.utc).isoformat()
    now_utc = now.astimezone(timezone.utc).isoformat()
    cutoff = min(end_utc, now_utc)
    async with db_connect() as db:
        rows = await (await db.execute(
            """WITH candidates AS (
                   SELECT user_id FROM messages WHERE chat_id=? AND user_id IS NOT NULL AND created_at<?
                   UNION SELECT user_id FROM membership_events WHERE chat_id=? AND occurred_at<?
                   UNION SELECT unnest(?::text[])
               ), latest AS (
                   SELECT DISTINCT ON (user_id) user_id,event_type
                   FROM membership_events WHERE chat_id=? AND occurred_at<?
                   ORDER BY user_id,occurred_at DESC,id DESC
               ), following AS (
                   SELECT DISTINCT ON (user_id) user_id,event_type
                   FROM membership_events WHERE chat_id=? AND occurred_at>=?
                   ORDER BY user_id,occurred_at,id
               ), observed AS (
                   SELECT DISTINCT user_id FROM messages WHERE chat_id=? AND created_at<?
               ), current_latest AS (
                   SELECT DISTINCT ON (user_id) user_id,event_type,occurred_at
                   FROM membership_events WHERE chat_id=? AND occurred_at<?
                   ORDER BY user_id,occurred_at DESC,id DESC
               ), current_observed AS (
                   SELECT user_id,MAX(created_at) AS last_message
                   FROM messages WHERE chat_id=? AND user_id IS NOT NULL AND created_at<? GROUP BY user_id
               ), daily AS (
                   SELECT user_id, COUNT(*) AS day_count FROM messages
                   WHERE chat_id=? AND created_at>=? AND created_at<? GROUP BY user_id
               )
               SELECT c.user_id, COALESCE(daily.day_count,0) AS day_count
               FROM candidates c LEFT JOIN latest l USING(user_id)
               LEFT JOIN following f USING(user_id) LEFT JOIN observed o USING(user_id)
               LEFT JOIN current_latest cl USING(user_id)
               LEFT JOIN current_observed co USING(user_id)
               LEFT JOIN daily USING(user_id)
               WHERE (CASE WHEN ?::boolean THEN c.user_id=ANY(?::text[])
                           WHEN cl.event_type='joined' THEN TRUE
                           WHEN cl.event_type='left' THEN COALESCE(co.last_message>cl.occurred_at,FALSE)
                           ELSE co.user_id IS NOT NULL END)
                 AND (CASE WHEN ?::boolean THEN TRUE
                           WHEN l.event_type IS NOT NULL THEN l.event_type='joined'
                           WHEN f.event_type IS NOT NULL THEN f.event_type='left'
                           ELSE o.user_id IS NOT NULL END)
               ORDER BY day_count,c.user_id""",
            (chat_id, now_utc, chat_id, now_utc, member_ids or [], chat_id, cutoff,
             chat_id, cutoff, chat_id, cutoff, chat_id, now_utc, chat_id, now_utc,
             chat_id, start_utc, cutoff, member_ids is not None, member_ids or [],
             day_offset == 0),
        )).fetchall()
    return selected_date.isoformat(), rows


async def cleanup_old_data():
    """Apply retention to message text and delivered mention records; 0 disables cleanup."""
    if settings.retention_days <= 0:
        return
    cutoff = (utc_now() - timedelta(days=settings.retention_days)).isoformat()
    async with db_connect() as db:
        # Keep aggregate user counts, but delete detailed message history after retention.
        await db.execute("DELETE FROM messages WHERE created_at < ?", (cutoff,))
        await db.execute("DELETE FROM mentions WHERE created_at < ? AND status IN ('delivered','unresolved')", (cutoff,))
        # Keep identifiers permanently: deleting them allows old webhook replays to inflate XP.
        await db.commit()



# user_search
"""Bounded, literal nickname lookup; never expose internal user IDs in chat."""

async def search_users(query):
    query = query.strip()[:100]
    if not query: return []
    async with db_connect() as db:
        result = await (await db.execute("""SELECT u.user_id,u.display_name,u.last_seen FROM users u
            WHERE strpos(lower(coalesce(u.display_name,'')),lower(?))>0 OR EXISTS
            (SELECT 1 FROM nickname_history h WHERE h.user_id=u.user_id AND
            (strpos(lower(h.old_name),lower(?))>0 OR strpos(lower(h.new_name),lower(?))>0))
            ORDER BY u.last_seen DESC,u.user_id LIMIT 21""",(query,query,query))).fetchall()
    return [dict(r) for r in result]

async def remember_results(chat, caller, found):
    import json, time, hashlib
    key = 'search:' + hashlib.sha256(json.dumps([chat,caller]).encode()).hexdigest()
    async with db_connect() as db:
        await db.execute('INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,json.dumps([time.time()+300, [r['user_id'] for r in found[:20]]])))
        await db.execute('DELETE FROM bot_metadata WHERE key=?', ('search_pick:' + key[7:],))

async def selected_user(chat, caller, number):
    import json, time, hashlib
    key = 'search:' + hashlib.sha256(json.dumps([chat,caller]).encode()).hexdigest()
    async with db_connect() as db:
        row = await (await db.execute('SELECT value FROM bot_metadata WHERE key=?',(key,))).fetchone()
        if not row: return None
        expires, ids = json.loads(row['value'])
        if expires < time.time() or not 1 <= number <= len(ids): return None
        result = await (await db.execute('SELECT user_id,display_name FROM users WHERE user_id=?',(ids[number-1],))).fetchone()
        return dict(result) if result else None


# group_names
"""Persistent group-name cache using the existing metadata table."""

log = logging.getLogger(__name__)
REFRESH_SECONDS = 3600


async def group_name_for(chat_id, api, *, force=False, fallback=None):
    if not chat_id or not chat_id.startswith('group:'):
        return fallback
    key = f'group_name:{chat_id}'
    cached = {}
    try:
        async with db_connect() as db:
            row = await (await db.execute('SELECT value FROM bot_metadata WHERE key=?', (key,))).fetchone()
        if row:
            cached = json.loads(row['value'])
        if not force and time.time() - cached.get('checked_at', 0) < REFRESH_SECONDS:
            return cached.get('name') or fallback
        name = cached.get('name')
        try:
            summary = await retry_read(lambda: api.get_group_summary(chat_id.split(':', 1)[1]))
            actual = field(summary, 'group_name', 'groupName')
            if actual:
                name = actual
        except Exception:
            log.info('그룹 이름 조회 실패: 기존 이름 유지')
        async with db_connect() as db:
            await db.execute('INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, json.dumps({'name': name, 'checked_at': time.time()}, ensure_ascii=False)))
            await db.commit()
        return name or fallback
    except Exception:
        log.exception('그룹 이름 캐시 처리 실패')
        return cached.get('name') or fallback


# admin_actions
"""Transactional web moderation, with durable audit records."""

async def cancel_latest_warning(db, chat_id, target_id, issuer_id, cancelled_at):
    """Atomically cancel one active warning; shared by LINE and dashboard."""
    return await (await db.execute(
        """UPDATE moderation_warnings SET active=FALSE,cancelled_by=?,cancelled_at=?
           WHERE id=(SELECT id FROM moderation_warnings WHERE chat_id=? AND target_id=?
                     AND active=TRUE ORDER BY id DESC LIMIT 1 FOR UPDATE)
             AND active=TRUE RETURNING id""",
        (issuer_id, cancelled_at, chat_id, target_id),
    )).fetchone()


async def issue_warnings(db, chat_id, target_id, issuer_id, created_at, amount, reason):
    if type(amount) is not int or not 1 <= amount <= 100 or len(reason) > 500:
        raise ValueError("경고 개수 또는 사유를 확인해 주세요.")
    return await db.conn.fetch(
        """INSERT INTO moderation_warnings(chat_id,target_id,issuer_id,created_at,reason)
           SELECT $1,$2,$3,$4,$5 FROM generate_series(1,$6::integer) RETURNING id""",
        chat_id, target_id, issuer_id, created_at, reason, amount)


async def cancel_warnings(db, chat_id, target_id, issuer_id, cancelled_at, amount, reason):
    if type(amount) is not int or not 1 <= amount <= 100 or len(reason) > 500:
        raise ValueError("경고 개수 또는 사유를 확인해 주세요.")
    # Cancel the requested number together, or leave all warnings unchanged.
    return await db.conn.fetch(
        """WITH candidates AS (
             SELECT id FROM moderation_warnings WHERE chat_id=$1 AND target_id=$2 AND active=TRUE
             ORDER BY id DESC LIMIT $5 FOR UPDATE
           ) UPDATE moderation_warnings SET active=FALSE,cancelled_by=$3,cancelled_at=$4,cancelled_reason=$6
             WHERE id IN (SELECT id FROM candidates) AND (SELECT COUNT(*) FROM candidates)=$5
             AND active=TRUE RETURNING id""",
        chat_id, target_id, issuer_id, cancelled_at, amount, reason)


async def moderate(user_id, action, reason, amount=1):
    reason=reason.strip()
    if action not in ('warn','cancel') or not reason or len(reason)>500 or type(amount) is not int or not 1 <= amount <= 100:
        raise HTTPException(422,'작업 및 사유를 확인해 주세요.')
    now=datetime.now(timezone.utc).isoformat()
    async with db_connect() as db:
        async with db.conn.transaction():
            room=await db.conn.fetchval("SELECT value FROM bot_metadata WHERE key='main_stats_room'")
            if not room: raise HTTPException(409,'본방 미설정')
            if not await db.conn.fetchval('SELECT 1 FROM users WHERE user_id=$1',user_id):
                raise HTTPException(404,'사용자 없음')
            if action=='warn':
                changed=await issue_warnings(db,room,user_id,'web-admin',now,amount,reason)
            else:
                changed=await cancel_warnings(db,room,user_id,'web-admin',now,amount,reason)
                if len(changed)!=amount: raise HTTPException(409,'취소할 경고 개수가 부족합니다.')
            await db.conn.executemany('INSERT INTO admin_audit(action,target_id,reason,created_at,warning_id) VALUES($1,$2,$3,$4,$5)',
                                     [(action,user_id,reason,now,row['id']) for row in changed])
    return {'ok':True,'warning_id':changed[0]['id'],'count':len(changed)}


async def verified_members(api, chat_id=None):
    """Return current members, never treating a cached name as membership proof."""
    import asyncio
    async with db_connect() as db:
        if not chat_id:
            row=await (await db.execute("SELECT value FROM bot_metadata WHERE key='main_stats_room'")).fetchone()
            chat_id=row[0] if row else None
        if not chat_id: return []
        candidates=await (await db.execute("SELECT user_id FROM messages WHERE chat_id=? AND user_id IS NOT NULL UNION SELECT user_id FROM membership_events WHERE chat_id=? UNION SELECT user_id FROM user_message_stats",(chat_id,chat_id))).fetchall()
    ids=await current_member_ids(chat_id,api)
    if ids is not None: return ids
    kind,_,raw=chat_id.partition(':')
    method=api.get_group_member_profile if kind=='group' else api.get_room_member_profile
    limit=asyncio.Semaphore(8)
    async def check(uid):
        async with limit:
            try:
                await retry_read(lambda: method(raw,uid))
                return uid
            except Exception as exc:
                if getattr(exc,'status',None)==404: return None
                raise
    return [uid for uid in await asyncio.gather(*(check(r[0]) for r in candidates)) if uid is not None]
