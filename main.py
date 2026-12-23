from __future__ import annotations

import asyncio
import logging
import os
import re
import json
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.messaging import (
    Configuration,
    ReplyMessageRequest,
    PushMessageRequest,
    TextMessage,
    ImageMessage,
    StickerMessage,
)
from linebot.v3.webhook import WebhookParser
from linebot.v3.webhooks import MessageEvent

load_dotenv()

from linebot_app import database, reports
from linebot_app.retry import retry_read
from linebot_app.commands import parse_command, normalize_command, analysis_period
from linebot_app.group_names import group_name_for
from linebot_app.database import db_connect
from linebot_app.line_utils import (
    event_occurred_at, field, iso_now, mention_targets, source_identity, utc_now,
)
from linebot_app.services import (
    claim_pending_mentions, cleanup_old_data, finish_claim, low_activity_users,
    membership_history, record_event, record_membership_event, statistics,
    set_main_stats_room, warning_count,
)



from linebot_app.config import settings
from linebot_app.exporters import (
    cleanup_expired_exports, create_database_export, resolve_export,
)
from linebot_app.line_client import create_line_clients, close_line_client
from linebot_app.scheduler import start_cleanup_task, stop_task

# 기존 핸들러와 서비스 코드의 인터페이스를 유지하면서 설정의 단일 출처를 사용한다.
CHANNEL_SECRET = settings.line_channel_secret
CHANNEL_ACCESS_TOKEN = settings.line_channel_access_token
ADMIN_USER_IDS = set(settings.admin_user_ids)
ECHO_MESSAGES = settings.echo_messages
TIMEZONE_NAME = settings.timezone
RETENTION_DAYS = settings.retention_days
MENTION_BATCH_LIMIT = settings.mention_batch_limit
MENTION_NOTIFICATIONS_ENABLED = settings.mention_notifications_enabled
MALE_GROUP_EMOJIS = settings.male_group_emojis
FEMALE_GROUP_EMOJIS = settings.female_group_emojis
MALE_DAILY_MIN_MESSAGES = settings.male_daily_min_messages
FEMALE_DAILY_MIN_MESSAGES = settings.female_daily_min_messages
WARNING_ALERT_THRESHOLD = settings.warning_alert_threshold
MAX_REPLY_CHARS = settings.max_reply_chars
PUBLIC_BASE_URL = settings.public_base_url
EXPORT_TTL = settings.export_ttl
EXPORT_DIR = settings.export_dir
ROLE_EMOJIS = {
    # 역할 이모티콘은 코드 기본값을 두지 않고 운영자가 /역할설정으로 지정한다.
    "방장": "",
    "관리자": "",
    "부방장": "",
    "여자": "",
    "남자미클": "",
    "남자노미클": "",
}

logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("linebot")

if not CHANNEL_SECRET or not CHANNEL_ACCESS_TOKEN:
    raise RuntimeError("LINE_CHANNEL_SECRET과 LINE_CHANNEL_ACCESS_TOKEN 환경변수를 설정해야 합니다.")

configuration = Configuration(access_token=CHANNEL_ACCESS_TOKEN)
parser = WebhookParser(CHANNEL_SECRET)








def format_datetime(value: str | None) -> str:
    """ISO 시각을 한국어 날짜·시간 형식으로 표시한다."""
    if not value:
        return "기록 없음"
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(ZoneInfo(TIMEZONE_NAME)).strftime("%Y년 %m월 %d일 %H:%M")
    except (ValueError, TypeError):
        return str(value)


def classify_user_group(display_name: str | None) -> tuple[str, int] | None:
    """등록된 남성/여성 이모티콘이 명확히 일치할 때만 그룹과 기준을 반환한다.

    어느 그룹에도 속하지 않거나 두 그룹 이모티콘이 모두 있으면 소통량 판정에서 제외한다.
    """
    name = display_name or ""
    male_match = any(emoji in name for emoji in MALE_GROUP_EMOJIS)
    female_match = any(emoji in name for emoji in FEMALE_GROUP_EMOJIS)
    if male_match and not female_match:
        return "남성", MALE_DAILY_MIN_MESSAGES
    if female_match and not male_match:
        return "여성", FEMALE_DAILY_MIN_MESSAGES
    return None


def minimum_messages_for_name(display_name: str | None) -> int | None:
    classification = classify_user_group(display_name)
    return classification[1] if classification else None



def configured_group_emoji_label() -> str:
    """현재 DB/환경 설정에서 불러온 그룹 이모티콘만 안내 문구에 표시한다."""
    male = ", ".join(MALE_GROUP_EMOJIS) or "미설정"
    female = ", ".join(FEMALE_GROUP_EMOJIS) or "미설정"
    return f"{male} 남성 / {female} 여성"


async def init_db():
    """Initialize PostgreSQL and restore persisted activity settings."""
    global MALE_GROUP_EMOJIS, FEMALE_GROUP_EMOJIS
    global MALE_DAILY_MIN_MESSAGES, FEMALE_DAILY_MIN_MESSAGES, ROLE_EMOJIS

    try:
        loaded = await database.initialize_database()

        if "activity_male_emojis" in loaded:
            MALE_GROUP_EMOJIS = tuple(
                json.loads(loaded["activity_male_emojis"])
            )

        if "activity_female_emojis" in loaded:
            FEMALE_GROUP_EMOJIS = tuple(
                json.loads(loaded["activity_female_emojis"])
            )

        if set(MALE_GROUP_EMOJIS) & set(FEMALE_GROUP_EMOJIS):
            raise RuntimeError(
                "DB의 남성/여성 이모티콘 설정이 중복됩니다. "
                "/소통설정으로 수정해 주세요."
            )

        if "activity_male_min" in loaded:
            MALE_DAILY_MIN_MESSAGES = max(
                1, int(loaded["activity_male_min"])
            )

        if "activity_female_min" in loaded:
            FEMALE_DAILY_MIN_MESSAGES = max(
                1, int(loaded["activity_female_min"])
            )

        for role_name in ROLE_EMOJIS:
            key = f"role_emoji_{role_name}"
            if key in loaded:
                ROLE_EMOJIS[role_name] = loaded[key]

        defaults = {
            **{f"role_emoji_{name}": emoji for name, emoji in ROLE_EMOJIS.items()},
            "activity_male_emojis": json.dumps(
                list(MALE_GROUP_EMOJIS), ensure_ascii=False
            ),
            "activity_female_emojis": json.dumps(
                list(FEMALE_GROUP_EMOJIS), ensure_ascii=False
            ),
            "activity_male_min": str(MALE_DAILY_MIN_MESSAGES),
            "activity_female_min": str(FEMALE_DAILY_MIN_MESSAGES),
        }

        async with db_connect() as db:
            for key, value in defaults.items():
                await db.execute(
                    """
                    INSERT INTO bot_metadata(key, value)
                    VALUES(?, ?)
                    ON CONFLICT(key) DO NOTHING
                    """,
                    (key, value),
                )
            await db.commit()

    except Exception:
        await database.close_pool()
        raise

















async def format_stats(title, stats, source_type=None, chat_raw_id=None, api=None):
    lines = [
        f"📊 {title} · {stats['date']}",
        "━━━━━━━━━━",
        f"💬 누적 메시지  {stats['total']:,}개",
        f"📅 해당 날짜 메시지  {stats['day_count']:,}개",
        f"👥 해당 날짜 활동 사용자  {stats['users']:,}명",
        f"🎯 그룹별 하루 최소 소통량: {configured_group_emoji_label()} · 남성 {MALE_DAILY_MIN_MESSAGES:,}개 / 여성 {FEMALE_DAILY_MIN_MESSAGES:,}개",
        "",
        "👥 해당 날짜 전체 활동 사용자",
    ]
    if not stats["top"]:
        lines.append("해당 날짜에 집계된 메시지가 없어요.")
    else:
        medals = ["🥇", "🥈", "🥉"]
        for i, row in enumerate(stats["top"]):
            user_id = row["user_id"]
            name = None
            if api is not None:
                name = await display_name_for(source_type or "user", chat_raw_id, user_id, api)
            medal = medals[i] if i < len(medals) else f"{i + 1}."
            lines.append(f"{medal} {name or user_id}  ·  {row['count']:,}개")
    return "\n".join(lines)






async def display_name_for(
    source_type: str, chat_raw_id: str | None, user_id: str | None, api, *, force_refresh: bool = False
):
    """Return the current LINE display name, optionally bypassing the local cache."""
    if not user_id:
        return None

    # Profile requests are comparatively slow and rate-limited; reuse a fresh DB value.
    async with db_connect() as db:
        cached = await (await db.execute(
            "SELECT display_name, display_name_updated_at FROM users WHERE user_id=?",
            (user_id,),
        )).fetchone()
    if not force_refresh and cached and cached["display_name"] and cached["display_name_updated_at"]:
        try:
            updated_at = datetime.fromisoformat(cached["display_name_updated_at"])
            if updated_at.tzinfo is None:
                updated_at = updated_at.replace(tzinfo=timezone.utc)
            if utc_now() - updated_at < timedelta(hours=settings.profile_cache_ttl_hours):
                return cached["display_name"]
        except (ValueError, TypeError):
            pass

    try:
        if source_type == "group" and chat_raw_id:
            profile = await retry_read(lambda: api.get_group_member_profile(chat_raw_id, user_id))
        elif source_type == "room" and chat_raw_id:
            profile = await retry_read(lambda: api.get_room_member_profile(chat_raw_id, user_id))
        else:
            profile = await retry_read(lambda: api.get_profile(user_id))
        name = field(profile, "display_name", "displayName")
        if name:
            async with db_connect() as db:
                await reports.save_name(db, user_id, name)
            return name
    except Exception as exc:
        log.debug("사용자 %s의 프로필을 조회할 수 없습니다: %s", user_id, exc)
    return cached["display_name"] if cached and cached["display_name"] else None





@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()

    client, app.state.line_api, app.state.line_blob_api = create_line_clients(CHANNEL_ACCESS_TOKEN)

    from linebot_app.error_alerts import ErrorAlerts, send_server_alert
    app.state.error_alerts = ErrorAlerts()
    app.state.notify_error = lambda: app.state.error_alerts.notify(lambda: send_server_alert(app.state.line_api))
    task = start_cleanup_task(app.state.notify_error)
    weekly_task = asyncio.create_task(reports.weekly_loop(app.state.line_api))

    try:
        yield
    finally:
        await stop_task(weekly_task)
        await stop_task(task)
        await app.state.error_alerts.close()
        await close_line_client(client)
        await database.close_pool()



app = FastAPI(title="LINE 커뮤니티 봇", version="2.1.0", lifespan=lifespan)


@app.middleware("http")
async def operational_metrics(request: Request, call_next):
    from linebot_app.monitoring import record_request
    start = time.monotonic()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        if request.url.path.startswith("/api/dashboard/"):
            response.headers["Cache-Control"] = "no-store"
        return response
    finally:
        record_request(status, time.monotonic() - start)
        if status >= 500 and hasattr(request.app.state, "notify_error"):
            request.app.state.notify_error()


DASHBOARD_DIR = Path(__file__).resolve().parent / "linebot_app" / "web"


@app.get("/", include_in_schema=False)
async def dashboard_home():
    """Serve the dark operations dashboard; the data API remains token-protected."""
    dashboard_file = DASHBOARD_DIR / "index.html"
    if not dashboard_file.is_file():
        return {"status": "ok", "service": "line-community-bot"}
    return FileResponse(dashboard_file, media_type="text/html; charset=utf-8")


@app.get("/health", include_in_schema=False)
async def health():
    return {"status": "ok", "service": "line-community-bot"}


from linebot_app.dashboard import router as dashboard_router, authorize
app.include_router(dashboard_router)

@app.get("/api/dashboard/summary")
async def dashboard_summary(request: Request):
    """Return operational metrics only to a caller with the dashboard admin token."""
    authorize(request)

    current = await statistics()
    async with db_connect() as db:
        users_row = await (await db.execute("SELECT COUNT(*) AS n FROM users")).fetchone()
        chats_row = await (await db.execute("SELECT COUNT(DISTINCT chat_id) AS n FROM messages")).fetchone()
        pending_row = await (await db.execute("SELECT COUNT(*) AS n FROM mentions WHERE status='pending'")).fetchone()
    return {
        "status": "ok",
        "date": current["date"],
        "messages_total": int(current["total"] or 0),
        "messages_today": int(current["day_count"] or 0),
        "active_users_today": int(current["users"] or 0),
        "users_total": int(users_row["n"] or 0),
        "chats_total": int(chats_row["n"] or 0),
        "pending_mentions": int(pending_row["n"] or 0),
        "retention_days": RETENTION_DAYS,
    }


@app.get("/api/dashboard/activity")
async def dashboard_activity(request: Request):
    authorize(request)
    from collections import Counter, defaultdict
    async with db_connect() as db:
        room = await reports.meta(db, "main_stats_room")
        if not room: return {"configured": False, "days": []}
        end = reports.today()
        start = end - timedelta(days=6)
        data = await reports.messages(db, room, start, end+timedelta(days=1))
    counts = Counter(t.date() for _,t in data)
    active = defaultdict(set)
    for r,t in data: active[t.date()].add(r['user_id'])
    return {"configured": True, "days": [{"date": str(start+timedelta(days=i)), "messages": counts[start+timedelta(days=i)], "users": len(active[start+timedelta(days=i)])} for i in range(7)]}


@app.get("/health/db")
async def health_db():
    async with db_connect() as db:
        await (await db.execute("SELECT 1")).fetchone()
    return {"status": "ok", "database": "ok"}


@app.get("/exports/{token}")
async def download_database_export(token: str):
    """유효한 임시 토큰으로 JSON 백업 파일을 내려받는다."""
    file_path = resolve_export(token)
    if file_path is None:
        raise HTTPException(status_code=404, detail="다운로드 링크가 만료되었거나 유효하지 않습니다.")
    return FileResponse(file_path, media_type="application/json", filename="데이터베이스_내보내기.json")


@app.post("/callback")
async def callback(request: Request):
    signature = request.headers.get("X-Line-Signature")
    if not signature:
        raise HTTPException(status_code=400, detail="LINE 서명 헤더가 없습니다.")
    body_bytes = await request.body()
    try:
        events = parser.parse(body_bytes.decode("utf-8"), signature)
    except InvalidSignatureError:
        raise HTTPException(status_code=400, detail="LINE 서명이 올바르지 않습니다.")
    except Exception:
        log.exception("웹훅 요청 본문을 해석하지 못했습니다.")
        raise HTTPException(status_code=400, detail="웹훅 요청 형식이 올바르지 않습니다.")

    api = request.app.state.line_api
    for event in events:
        event_type = str(field(event, "type", default="") or "")
        if event_type in {"memberJoined", "memberLeft"}:
            source = field(event, "source")
            _, chat_id, source_type = source_identity(source)
            raw_chat_id = field(source, "group_id", "groupId", "room_id", "roomId")
            if not chat_id or not raw_chat_id:
                log.info("대화방 식별 정보가 없어 입퇴장 이벤트를 건너뜁니다.")
                continue
            membership_type = "joined" if event_type == "memberJoined" else "left"
            event_id = field(event, "webhook_event_id", "webhookEventId")
            occurred_at = event_occurred_at(event)
            chat_name = await group_name_for(chat_id, api)
            if not chat_name:
                chat_name = ("그룹" if source_type == "group" else "대화방") + f" ({str(raw_chat_id)[-6:]})"
            membership_payload = field(event, "joined" if membership_type == "joined" else "left")
            members = field(membership_payload, "members", default=[]) or []
            welcome_lines = []
            for member in members:
                member_id = field(member, "user_id", "userId")
                if not member_id:
                    continue
                try:
                    inserted = await record_membership_event(
                        event_id, chat_id, str(member_id), membership_type, occurred_at, chat_name
                    )
                except Exception:
                    log.exception("입퇴장 이벤트를 저장하지 못했습니다.")
                    raise HTTPException(status_code=500, detail="입퇴장 기록 저장 중 오류가 발생했습니다.")

                if inserted and membership_type == "joined":
                    async with db_connect() as db:
                        welcome_row = await (await db.execute(
                            "SELECT value FROM bot_metadata WHERE key=?",
                            (f"welcome:{chat_id}",),
                        )).fetchone()
                    if welcome_row and welcome_row["value"]:
                        try:
                            welcome_config = json.loads(welcome_row["value"])
                            if welcome_config.get("enabled") and welcome_config.get("message"):
                                member_name = await display_name_for(
                                    source_type, str(raw_chat_id), str(member_id), api,
                                    force_refresh=True,
                                ) or "새 멤버"
                                welcome_text = welcome_config["message"].replace("{이름}", member_name)
                                welcome_text = welcome_text.replace("{user_id}", str(member_id))
                                welcome_lines.append(welcome_text)
                        except Exception:
                            log.exception("입장 환영 문구를 준비하지 못했습니다.")

            if welcome_lines:
                try:
                    welcome_message = TextMessage(text="\n\n".join(welcome_lines)[:MAX_REPLY_CHARS])
                    reply_token = field(event, "reply_token", "replyToken")
                    if reply_token:
                        await api.reply_message(ReplyMessageRequest(
                            reply_token=reply_token, messages=[welcome_message]
                        ))
                    else:
                        await api.push_message(PushMessageRequest(
                            to=str(raw_chat_id), messages=[welcome_message]
                        ))
                except Exception:
                    log.exception("입장 환영 메시지를 전송하지 못했습니다.")

            continue

        if event_type == "join":
            _, joined_chat_id, _ = source_identity(field(event, "source"))
            await group_name_for(joined_chat_id, api, force=True)
        if not isinstance(event, MessageEvent):
            continue
        source = event.source
        message = event.message
        user_id, chat_id, source_type = source_identity(source)
        if not chat_id:
            log.info("대화방 식별 정보가 없어 이벤트를 건너뜁니다.")
            continue
        if source_type == "group":
            await group_name_for(chat_id, api)
        message_type = field(message, "type", default="unknown")
        text = field(message, "text") if message_type == "text" else None
        event_id = field(event, "webhook_event_id", "webhookEventId")
        targets, unresolved, all_mentioned = mention_targets(message) if message_type == "text" else ([], 0, False)
        line_message_id = field(message, "id")
        quoted_message_id = field(message, "quoted_message_id", "quotedMessageId")
        try:
            result = await record_event(
                event_id, user_id, chat_id, message_type, text, targets, unresolved,
                line_message_id=line_message_id, quoted_message_id=quoted_message_id,
                all_mentioned=all_mentioned,
            )
        except Exception:
            log.exception("이벤트를 데이터베이스에 저장하지 못했습니다.")
            # Non-2xx encourages LINE retry. Idempotency prevents duplicate DB rows on retry.
            raise HTTPException(status_code=500, detail="이벤트 저장 중 오류가 발생했습니다.")
        if result is None:
            continue
        stripped = normalize_command(text) if text else ""
        reply_parts: list[str] = []
        claim = None
        raw_chat_id = field(source, "group_id", "groupId", "room_id", "roomId")
        sender_display_name = await display_name_for(
            source_type, raw_chat_id, user_id, api
        ) if user_id else None
        matched_roles = [
            role for role, emoji in ROLE_EMOJIS.items()
            if emoji and emoji in (sender_display_name or "")
        ]
        # 기존 ADMIN_USER_IDS 권한은 유지하고, 이름 이모티콘으로 방장/관리자를 추가 판별한다.
        is_admin = bool(
            user_id and user_id in ADMIN_USER_IDS
        ) or any(role in {"방장", "관리자"} for role in matched_roles)

        parsed = parse_command(stripped)
        command = parsed.name
        stats_day_offset = parsed.stats_day_offset
        low_activity_offset = parsed.low_activity_offset
        activity_settings_argument = parsed.activity_settings_argument
        keyword_settings_argument = parsed.keyword_settings_argument
        permission_settings_argument = parsed.permission_settings_argument
        welcome_settings_argument = parsed.welcome_settings_argument
        main_room_settings_argument = parsed.main_room_settings_argument

        # 방장/관리자는 상위 운영자이며, 부방장 및 일반 역할의 명령 권한은
        # bot_metadata의 role_permissions JSON 설정으로 개별 제어한다.
        owner_role = "방장" in matched_roles
        manager_role = "관리자" in matched_roles
        elevated_admin = bool(user_id and user_id in ADMIN_USER_IDS) or owner_role or manager_role
        role_permissions = {}
        async with db_connect() as db:
            permission_row = await (await db.execute(
                "SELECT value FROM bot_metadata WHERE key=?", ("role_permissions",)
            )).fetchone()
        if permission_row and permission_row[0]:
            try:
                role_permissions = json.loads(permission_row[0])
            except (TypeError, ValueError):
                role_permissions = {}
        caller_role = next((r for r in ("방장", "관리자", "부방장", "여자", "남자미클", "남자노미클") if r in matched_roles), None)
        command_permissions = (role_permissions.get(caller_role, []) or []) if caller_role else []
        can_use_admin_command = elevated_admin or command in command_permissions

        # 키워드 반응 설정의 대기 세션은 관리자/대화방 단위로 저장되어 재시작 후에도 이어진다.
        # 취소 명령은 대기 중에도 우선 처리한다.
        if can_use_admin_command and command == "keyword_settings" and keyword_settings_argument.casefold() == "취소":
            async with db_connect() as db:
                await db.execute("DELETE FROM keyword_setup_sessions WHERE chat_id=? AND admin_user_id=?", (chat_id, user_id))
                await db.execute("DELETE FROM keyword_setup_items WHERE chat_id=? AND admin_user_id=?", (chat_id, user_id))
                await db.commit()
            await api.reply_message(ReplyMessageRequest(reply_token=event.reply_token, messages=[TextMessage(text="키워드 설정을 취소했어요.")]))
            continue

        if can_use_admin_command:
            async with db_connect() as db:
                setup_session = await (await db.execute(
                    "SELECT keyword, expected_count FROM keyword_setup_sessions WHERE chat_id=? AND admin_user_id=?",
                    (chat_id, user_id),
                )).fetchone()
            if setup_session and not (command == "keyword_settings" and keyword_settings_argument):
                item_type = message_type
                item_values = {"text_content": None, "sticker_package_id": None, "sticker_id": None, "image_data": None, "content_type": None}
                if message_type == "text" and text and text.strip() and not text.strip().startswith("/"):
                    item_values["text_content"] = text.strip()
                elif message_type == "sticker":
                    item_values["sticker_package_id"] = str(field(message, "package_id", "packageId", default="") or "")
                    item_values["sticker_id"] = str(field(message, "sticker_id", "stickerId", default="") or "")
                    if not item_values["sticker_package_id"] or not item_values["sticker_id"]:
                        item_type = "unsupported"
                elif message_type == "image":
                    if not PUBLIC_BASE_URL:
                        item_type = "unsupported"
                    else:
                        try:
                            content = await request.app.state.line_blob_api.get_message_content(str(line_message_id))
                            item_values["image_data"] = bytes(content)
                            item_values["content_type"] = "image/jpeg"
                        except Exception:
                            log.exception("키워드 설정용 사진을 가져오지 못했습니다.")
                            item_type = "unsupported"
                else:
                    item_type = "unsupported"

                if item_type != "unsupported":
                    async with db_connect() as db:
                        count_row = await (await db.execute(
                            "SELECT COUNT(*) AS n FROM keyword_setup_items WHERE chat_id=? AND admin_user_id=?",
                            (chat_id, user_id),
                        )).fetchone()
                        position = int(count_row["n"]) + 1
                        await db.execute(
                            """INSERT INTO keyword_setup_items
                               (chat_id,admin_user_id,position,item_type,text_content,sticker_package_id,sticker_id,image_data,content_type)
                               VALUES(?,?,?,?,?,?,?,?,?)""",
                            (chat_id, user_id, position, item_type, item_values["text_content"],
                             item_values["sticker_package_id"], item_values["sticker_id"],
                             item_values["image_data"], item_values["content_type"]),
                        )
                        count_row = await (await db.execute(
                            "SELECT COUNT(*) AS n FROM keyword_setup_items WHERE chat_id=? AND admin_user_id=?",
                            (chat_id, user_id),
                        )).fetchone()
                        collected = int(count_row["n"])
                        expected = int(setup_session["expected_count"])
                        keyword = setup_session["keyword"]
                        if collected >= expected:
                            await db.execute("DELETE FROM keyword_reaction_items WHERE chat_id=? AND keyword=?", (chat_id, keyword))
                            await db.execute(
                                "INSERT INTO keyword_reactions(chat_id,keyword,updated_at) VALUES(?,?,?) ON CONFLICT(chat_id,keyword) DO UPDATE SET updated_at=excluded.updated_at",
                                (chat_id, keyword, iso_now()),
                            )
                            staged = await (await db.execute(
                                "SELECT * FROM keyword_setup_items WHERE chat_id=? AND admin_user_id=? ORDER BY position",
                                (chat_id, user_id),
                            )).fetchall()
                            for staged_item in staged:
                                media_key = secrets.token_urlsafe(24) if staged_item["item_type"] == "image" else None
                                await db.execute(
                                    """INSERT INTO keyword_reaction_items
                                       (media_key,chat_id,keyword,position,item_type,text_content,sticker_package_id,sticker_id,image_data,content_type)
                                       VALUES(?,?,?,?,?,?,?,?,?,?)""",
                                    (media_key, chat_id, keyword, staged_item["position"], staged_item["item_type"],
                                     staged_item["text_content"], staged_item["sticker_package_id"], staged_item["sticker_id"],
                                     staged_item["image_data"], staged_item["content_type"]),
                                )
                            await db.execute("DELETE FROM keyword_setup_items WHERE chat_id=? AND admin_user_id=?", (chat_id, user_id))
                            await db.execute("DELETE FROM keyword_setup_sessions WHERE chat_id=? AND admin_user_id=?", (chat_id, user_id))
                        await db.commit()
                    if collected >= expected:
                        response_text = f"✅ 키워드 '{keyword}'의 반응 메시지 {expected}개를 저장했어요."
                    else:
                        response_text = f"📥 {keyword} 반응 메시지 {collected}/{expected}개 저장 완료예요. 다음 메시지를 보내 주세요."
                else:
                    response_text = "⚠️ 텍스트, 사진 또는 LINE 스티커만 설정할 수 있어요. 이 메시지는 개수에 포함하지 않았어요."
                    if message_type == "image" and not PUBLIC_BASE_URL:
                        response_text += " 사진 저장에는 공개 HTTPS 주소를 가리키는 PUBLIC_BASE_URL 환경변수가 필요해요."
                await api.reply_message(ReplyMessageRequest(reply_token=event.reply_token, messages=[TextMessage(text=response_text)]))
                continue

        if message_type != "text" or not text:
            continue

        # 명령어 처리: 답장은 아래 공통 처리 구간에서 한 번에 전송한다.
        if command == "personal":
            from linebot_app.personal_handler import personal_response
            response_text, outgoing = await personal_response(stripped, user_id, minimum_messages_for_name(sender_display_name), sender_display_name)
            if outgoing is not None:
                await api.reply_message(ReplyMessageRequest(reply_token=event.reply_token, messages=[outgoing]))
                continue
            reply_parts.append(response_text)
        elif command == "settings_overview":
            if not elevated_admin:
                reply_parts.append("사용 권한이 없어요.")
            elif stripped not in {"/설정", "/설정 본방 확인", "/설정 주간보고 확인"}:
                reply_parts.append("사용법: /도움말 설정")
            else:
                async with db_connect() as db:
                    main = await reports.meta(db, "main_stats_room")
                    admin = await reports.meta(db, "admin_report_room")
                    enabled = await reports.meta(db, "weekly_enabled")
                main_name = (await group_name_for(main, api) or "이름 미확인") if main else "미설정"
                admin_name = (await group_name_for(admin, api) or "이름 미확인") if admin else "미설정"
                if stripped == "/설정 본방 확인": reply_parts.append(f"본방: {main_name}")
                elif stripped == "/설정 주간보고 확인": reply_parts.append(f"자동 주간 보고: {'켜짐' if enabled == 'true' else '꺼짐'}")
                else: reply_parts.append(f"봇 설정\n본방: {main_name}\n관리자방: {admin_name}\n자동 주간 보고: {'켜짐' if enabled == 'true' else '꺼짐'}\n\n상세 사용법: /도움말 설정")
        elif command == "user_search":
            from linebot_app.user_search import search_users, remember_results
            if not elevated_admin: reply_parts.append("사용 권한이 없어요.")
            elif not stripped.partition(" ")[2]: reply_parts.append("사용법: /검색 닉네임")
            else:
                found = await search_users(stripped.partition(" ")[2])
                await remember_results(chat_id,user_id,found)
                reply_parts.append("\n".join(["닉네임 검색 · 5분간 /유저 번호 또는 /닉변 번호", *[f"{i}. {r['display_name'] or '이름 미확인'} · {r['last_seen'][:10]}" for i,r in enumerate(found[:20],1)], *(["검색어를 더 구체적으로 입력해 주세요."] if len(found)>20 else [])]) if found else "검색 결과가 없어요.")
        elif command in {"user_report", "nickname_report", "activity_report", "weekly_report", "admin_report_room"}:
            payload = None
            if not elevated_admin:
                reply_parts.append("사용 권한이 없어요.")
            elif command == "admin_report_room":
                async with db_connect() as db:
                    if stripped == "/관리자방설정 해제":
                        await db.execute("DELETE FROM bot_metadata WHERE key=?",("admin_report_room",))
                        reply_parts.append("관리자방 설정을 해제했어요.")
                    elif stripped == "/관리자방설정 확인":
                        room = await reports.meta(db,"admin_report_room")
                        reply_parts.append((await group_name_for(room,api) or room) if room else "관리자방 미설정")
                    elif stripped == "/관리자방설정" and source_type in {"group","room"}:
                        await reports.put(db,"admin_report_room",chat_id)
                        reply_parts.append("관리자방으로 설정했어요.")
                    else: reply_parts.append("사용법: /설정 관리자방 [해제]")
            elif command in {"user_report", "nickname_report"}:
                from linebot_app.user_search import selected_user
                arg = stripped.partition(" ")[2]
                selected = await selected_user(chat_id,user_id,int(arg)) if not targets and arg.isascii() and arg.isdigit() and len(arg)<=2 else None
                if len(targets) != 1 and not selected:
                    reply_parts.append("사용법: /유저 @사용자 또는 /유저 번호 (검색 후 5분 이내)" if command == "user_report" else "사용법: /닉변 @사용자 또는 /닉변 번호 (검색 후 5분 이내)")
                else:
                    target = selected['user_id'] if selected else targets[0]
                    name = (selected['display_name'] if selected else await display_name_for(source_type, raw_chat_id, target, api, force_refresh=True)) or "이름 미확인"
                    if command == "nickname_report":
                        payload = await reports.history(target,name)
                    else:
                        async with db_connect() as db:
                            main = await reports.meta(db,"main_stats_room")
                        if not main:
                            reply_parts.append("본방을 먼저 설정해 주세요. (/설정 본방)")
                        else:
                            payload = await reports.profile(main,target,name,await group_name_for(main,api) or "본방")
            elif command == "activity_report":
                parts = stripped.split()
                if len(parts)>3 or (len(parts)==3 and (not parts[2].isdigit() or not 1<=int(parts[2])<=90)):
                    reply_parts.append("사용법: /분석 시간대 [1~90일]")
                else:
                    async with db_connect() as db:
                        main = await reports.meta(db,"main_stats_room")
                    if not main:
                        reply_parts.append("본방을 먼저 설정해 주세요. (/설정 본방)")
                    else:
                        payload = await reports.activity(main,await group_name_for(main,api) or "본방",int(parts[2]) if len(parts)==3 else 7)
            elif stripped in {"/분석 설정 켜기", "/분석 설정 끄기", "/주간보고 설정 켜기", "/주간보고 설정 끄기"}:
                async with db_connect() as db:
                    await reports.put(db,"weekly_enabled","true" if stripped.endswith("켜기") else "false")
                reply_parts.append("자동 주간 보고: " + ("켜짐" if stripped.endswith("켜기") else "꺼짐"))
            elif analysis_period(stripped) is not None:
                async with db_connect() as db:
                    main = await reports.meta(db,"main_stats_room")
                if not main: reply_parts.append("본방을 먼저 설정해 주세요. (/설정 본방)")
                else: payload = await reports.weekly(main,await group_name_for(main,api) or "본방", analysis_period(stripped))
            else:
                reply_parts.append("사용법: /분석 [지난주/이번주/한달] 또는 /분석 시간대 [일수]")
            if payload:
                try:
                    await api.reply_message(ReplyMessageRequest(reply_token=event.reply_token,messages=[await reports.message(payload)]))
                except Exception:
                    log.exception("이미지 보고서 전송 실패")
                continue
        elif command == "main_room_settings":
            if not elevated_admin:
                reply_parts.append("🔒 본방 설정은 방장과 관리자만 사용할 수 있어요.")
            elif source_type not in {"group", "room"}:
                reply_parts.append("❌ 그룹 또는 오픈채팅방에서만 본방을 설정할 수 있어요.")
            elif main_room_settings_argument == "해제":
                await set_main_stats_room(None)
                reply_parts.append("본방 설정을 해제했어요.")
            elif main_room_settings_argument:
                reply_parts.append("사용법: /설정 본방 [해제]")
            else:
                await set_main_stats_room(chat_id)
                reply_parts.append("본방으로 설정했어요.")
        elif command is None and stripped.startswith("/"):
            from linebot_app.help_text import usage_for
            usage = usage_for(stripped,admin=elevated_admin,granted=command_permissions)
            if usage: reply_parts.append(usage)
        elif command == "help":
            from linebot_app.help_text import build_help
            reply_parts.append(build_help(
                f"{configured_group_emoji_label()} · 남성 {MALE_DAILY_MIN_MESSAGES}개 / 여성 {FEMALE_DAILY_MIN_MESSAGES}개",
                admin=elevated_admin, granted=command_permissions, section=stripped.partition(" ")[2]
            ))
        elif command in {"stats", "stats group", "stats day", "stats all", "stats user"} and not elevated_admin:
            reply_parts.append("사용 권한이 없어요.")
        elif command == "stats user":
            # 지정 사용자 통계는 역할별 일반 명령어 권한과 무관하게 방장/관리자만 허용한다.
            if not elevated_admin:
                reply_parts.append(
                    "🔒 관리자 전용 명령어예요.\n"
                    "이 기능은 방장과 관리자만 사용할 수 있어요."
                )
            elif len(targets) != 1:
                reply_parts.append(
                    "❌ 조회할 사용자를 정확히 한 명 멘션해 주세요.\n"
                    "사용법: /통계 @사용자"
                )
            else:
                target_id = targets[0]
                local_timezone = ZoneInfo(TIMEZONE_NAME)
                local_start = datetime.combine(
                    datetime.now(local_timezone).date(),
                    datetime.min.time(),
                    tzinfo=local_timezone,
                )
                start_utc = local_start.astimezone(timezone.utc).isoformat()
                end_utc = (local_start + timedelta(days=1)).astimezone(
                    timezone.utc
                ).isoformat()

                async with db_connect() as db:
                    row = await (await db.execute(
                        """SELECT
                               COALESCE((SELECT total_count FROM user_message_stats WHERE user_id=?),0) AS total_count,
                               COALESCE((SELECT message_count FROM daily_user_message_stats WHERE user_id=? AND activity_date=?),0) AS today_count""",
                        (target_id, target_id, local_start.date()),
                    )).fetchone()

                target_name = await display_name_for(
                    source_type, raw_chat_id, target_id, api, force_refresh=True
                )
                total_count = int(row["total_count"] or 0)
                today_count = int(row["today_count"] or 0)
                reply_parts.append(
                    f"👤 {target_name or '알 수 없음'}의 활동 기록\n"
                    "━━━━━━━━━━\n"
                    f"💬 누적 채팅 수  {total_count:,}개\n"
                    f"📅 오늘 채팅 수  {today_count:,}개"
                )
        elif command in {"stats", "stats group", "stats day"}:
            raw_chat_id = field(source, "group_id", "groupId", "room_id", "roomId")
            offset = stats_day_offset if command == "stats day" else 0
            if offset > 365:
                reply_parts.append("❌ 최대 365일 전까지 조회할 수 있어요.\n예: /통계 -7")
            else:
                label = "본방 누적 통계" if command != "stats day" else f"본방 {offset}일 전 통계"
                reply_parts.append(await format_stats(
                    label, await statistics(None, offset), source_type, raw_chat_id, api
                ))
        elif command == "stats all":
            if elevated_admin:
                reply_parts.append(await format_stats("전체 통계", await statistics(), "user", None, api))
            else:
                reply_parts.append("사용 권한이 없어요.")
        elif command == "stats me":
            if not user_id:
                reply_parts.append("사용자 정보를 확인할 수 없어 통계를 표시할 수 없어요.")
            else:
                local_timezone = ZoneInfo(TIMEZONE_NAME)
                local_start = datetime.combine(
                    datetime.now(local_timezone).date(),
                    datetime.min.time(),
                    tzinfo=local_timezone,
                )
                start_utc = local_start.astimezone(timezone.utc).isoformat()
                end_utc = (local_start + timedelta(days=1)).astimezone(
                    timezone.utc
                ).isoformat()
                async with db_connect() as db:
                    row = await (await db.execute(
                        """SELECT
                               COALESCE((SELECT total_count FROM user_message_stats WHERE user_id=?),0) AS total_count,
                               COALESCE((SELECT message_count FROM daily_user_message_stats WHERE user_id=? AND activity_date=?),0) AS today_count""",
                        (user_id, user_id, local_start.date()),
                    )).fetchone()
                raw_chat_id = field(source, "group_id", "groupId", "room_id", "roomId")
                user_name = await display_name_for(
                    source_type, raw_chat_id, user_id, api, force_refresh=True
                )
                reply_parts.append(
                    f"👤 {user_name or '알 수 없음'}의 활동 기록\n"
                    "━━━━━━━━━━\n"
                    f"💬 누적 채팅 수  {int(row['total_count'] or 0):,}개\n"
                    f"📅 오늘 채팅 수  {int(row['today_count'] or 0):,}개"
                )
        elif command == "mentions":
            if not user_id:
                reply_parts.append("사용자 정보를 확인할 수 없어 멘션 기록을 표시할 수 없어요.")
            else:
                token, rows = await claim_pending_mentions(chat_id, user_id, MENTION_BATCH_LIMIT)
                if rows:
                    lines = ["📨 나에게 온 멘션·답장 기록", "━━━━━━━━━━━━━━"]
                    raw_chat_id = field(source, "group_id", "groupId", "room_id", "roomId")
                    for row in rows:
                        sender_name = await display_name_for(source_type, raw_chat_id, row["sender_id"], api)
                        type_label = {"mention": "📌 멘션", "reply": "💬 답장", "all_mention": "📣 전체 멘션"}.get(row["notification_type"], "📨 알림")
                        lines.append(
                            f"\n{type_label}"
                            f"\n👤 보낸 사람: {sender_name or row['sender_id']}"
                            f"\n📝 내용: {row['original_text']}"
                            f"\n🕒 시간: {format_datetime(row['created_at'])}"
                        )
                    reply_parts.append("\n".join(lines))
                    claim = (token, [r["id"] for r in rows])
                else:
                    reply_parts.append("📭 현재 대화방에서 새로 확인할 멘션이나 답장이 없어요.")
        elif command == "welcome_settings":
            if not elevated_admin:
                reply_parts.append("🔒 환영 메시지 설정은 방장과 관리자만 사용할 수 있어요.")
            else:
                async with db_connect() as db:
                    welcome_row = await (await db.execute(
                        "SELECT value FROM bot_metadata WHERE key=?",
                        (f"welcome:{chat_id}",),
                    )).fetchone()
                try:
                    welcome_config = json.loads(welcome_row["value"]) if welcome_row and welcome_row["value"] else {}
                except (TypeError, ValueError):
                    welcome_config = {}
                argument = welcome_settings_argument
                if not argument:
                    state = "켜짐" if welcome_config.get("enabled") else "꺼짐"
                    message = welcome_config.get("message") or "미설정"
                    reply_parts.append(
                        "👋 입장 환영 메시지 설정\n━━━━━━━━━━━━━━\n"
                        f"상태: {state}\n문구: {message}\n\n"
                        "사용법:\n"
                        "/환영설정 켜기\n/환영설정 끄기\n"
                        "/환영설정 문구 {이름}님, 환영합니다!\n"
                        "/환영설정 초기화\n"
                        "※ 문구에 {이름}을 넣으면 입장한 사람의 닉네임으로 바뀝니다."
                    )
                elif argument == "켜기":
                    if not welcome_config.get("message"):
                        reply_parts.append("❌ 먼저 환영 문구를 설정해 주세요. 예: /환영설정 문구 {이름}님, 환영합니다!")
                    else:
                        welcome_config["enabled"] = True
                        async with db_connect() as db:
                            await db.execute(
                                "INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                                (f"welcome:{chat_id}", json.dumps(welcome_config, ensure_ascii=False)),
                            )
                            await db.commit()
                        reply_parts.append("환영 메시지: 켜짐")
                elif argument == "끄기":
                    welcome_config["enabled"] = False
                    async with db_connect() as db:
                        await db.execute(
                            "INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                            (f"welcome:{chat_id}", json.dumps(welcome_config, ensure_ascii=False)),
                        )
                        await db.commit()
                    reply_parts.append("환영 메시지: 꺼짐")
                elif argument == "초기화":
                    async with db_connect() as db:
                        await db.execute("DELETE FROM bot_metadata WHERE key=?", (f"welcome:{chat_id}",))
                        await db.commit()
                    reply_parts.append("✅ 이 대화방의 환영 메시지 설정을 초기화했어요.")
                elif argument.startswith("문구 "):
                    message = argument[len("문구 "):].strip()
                    if not message or len(message) > 4500:
                        reply_parts.append("❌ 환영 문구는 1~4500자 사이로 입력해 주세요.")
                    else:
                        welcome_config["message"] = message
                        async with db_connect() as db:
                            await db.execute(
                                "INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                                (f"welcome:{chat_id}", json.dumps(welcome_config, ensure_ascii=False)),
                            )
                            await db.commit()
                        reply_parts.append("환영 문구를 저장했어요.")
                else:
                    reply_parts.append("❌ 사용법: /환영설정 켜기|끄기|문구 (내용)|초기화")

        elif command == "role_settings":
            if not elevated_admin:
                reply_parts.append("🔒 역할 이모티콘 설정은 관리자 전용이에요.")
            elif not parsed.role_settings_argument:
                lines = ["역할별 이름 이모티콘 설정", "━━━━━━━━━━━━━━"]
                lines.extend(f"• {role}: {emoji or '미설정'}" for role, emoji in ROLE_EMOJIS.items())
                lines.append("\n설정 방법: /역할설정 직급 이모티콘")
                lines.append("초기화 방법: /역할설정 직급 초기화")
                reply_parts.append("\n".join(lines))
            else:
                parts = parsed.role_settings_argument.split(maxsplit=1)
                role_aliases = {
                    "방장": "방장", "관리자": "관리자", "부방장": "부방장", "여자": "여자",
                    "남자미클": "남자미클", "남자노미클": "남자노미클",
                }
                role = role_aliases.get(parts[0])
                if not role or len(parts) != 2:
                    reply_parts.append(
                        "❌ 형식이 올바르지 않아요. 예: /역할설정 방장 (원하는 이모티콘)\n"
                        "가능한 역할: 방장, 관리자, 부방장, 여자미클, 남자미클, 남자노미클"
                    )
                else:
                    emoji = "" if parts[1].strip() == "초기화" else parts[1].strip()
                    if len(emoji) > 16 or any(ch.isspace() for ch in emoji):
                        reply_parts.append("❌ 이모티콘 하나를 공백 없이 입력해 주세요.")
                    elif emoji and any(other != role and value == emoji for other, value in ROLE_EMOJIS.items()):
                        reply_parts.append("❌ 같은 이모티콘을 여러 역할에 지정할 수 없어요.")
                    else:
                        async with db_connect() as db:
                            await db.execute(
                                "INSERT INTO bot_metadata(key,value) VALUES(?,?) "
                                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                                (f"role_emoji_{role}", emoji),
                            )
                            await db.commit()
                        ROLE_EMOJIS[role] = emoji
                        reply_parts.append(
                            f"✅ {role} 역할 이모티콘을 {emoji or '미설정'}(으)로 저장했어요."
                            + ("\n이 변경은 저장된 프로필 이름이 갱신된 뒤 권한 판정에 반영돼요." if role in {"방장", "관리자"} else "")
                        )
        elif command == "permission_settings":
            if not elevated_admin:
                reply_parts.append("🔒 권한 설정은 방장과 관리자만 변경할 수 있어요.")
            elif not permission_settings_argument:
                lines = ["🔐 직급별 명령어 권한", "━━━━━━━━━━━━━━", "사용법: /권한설정 직급 명령어 허용|차단", "예: /권한설정 부방장 경고 허용", "", "설정 가능한 직급: 부방장, 여자, 남자미클, 남자노미클", "명령어: 경고, 경고주의, 소통미달, 소통설정, 키워드, 입퇴장, 데이터베이스"]
                for role_name in ("부방장", "여자", "남자미클", "남자노미클"):
                    granted = role_permissions.get(role_name, [])
                    lines.append(f"\n{role_name}: " + (", ".join(granted) if granted else "허용된 명령어 없음"))
                reply_parts.append("\n".join(lines))
            else:
                parts = permission_settings_argument.split()
                role_aliases = {"부방장": "부방장", "여자": "여자", "남자미클": "남자미클", "남자노미클": "남자노미클"}
                command_aliases = {"경고": "warnings", "경고주의": "warning_alerts", "소통미달": "low_activity", "소통설정": "activity_settings", "키워드": "keyword_settings", "입퇴장": "membership", "데이터베이스": "db"}
                if len(parts) != 3 or parts[0] not in role_aliases or parts[1] not in command_aliases or parts[2] not in {"허용", "차단"}:
                    reply_parts.append("❌ 사용법: /권한설정 직급 명령어 허용|차단\n예: /권한설정 부방장 경고 허용")
                else:
                    role_name, command_name, action = role_aliases[parts[0]], command_aliases[parts[1]], parts[2]
                    if role_name == "부방장" and owner_role is False and manager_role is False and user_id not in ADMIN_USER_IDS:
                        reply_parts.append("🔒 권한이 없어요.")
                    else:
                        granted = set(role_permissions.get(role_name, []))
                        if action == "허용": granted.add(command_name)
                        else: granted.discard(command_name)
                        role_permissions[role_name] = sorted(granted)
                        async with db_connect() as db:
                            await db.execute(
                                "INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                                ("role_permissions", json.dumps(role_permissions, ensure_ascii=False)),
                            )
                            await db.commit()
                        reply_parts.append(f"✅ {role_name} 직급의 '{parts[1]}' 명령어를 {action}했어요.")
        elif command == "activity_settings":
            if not can_use_admin_command:
                reply_parts.append("🔒 소통 기준 설정은 관리자만 사용할 수 있어요.")
            elif not activity_settings_argument:
                reply_parts.append(
                    "⚙️ 현재 소통 기준 설정\n━━━━━━━━━━━━━━\n"
                    f"남성 이모티콘: {', '.join(MALE_GROUP_EMOJIS)}\n"
                    f"남성 하루 기준: {MALE_DAILY_MIN_MESSAGES}개\n\n"
                    f"여성 이모티콘: {', '.join(FEMALE_GROUP_EMOJIS)}\n"
                    f"여성 하루 기준: {FEMALE_DAILY_MIN_MESSAGES}개\n\n"
                    "변경 명령어:\n"
                    "/소통설정 남성기준 90\n/소통설정 여성기준 70\n"
                    f"/소통설정 남성이모티콘 {','.join(MALE_GROUP_EMOJIS) or '이모티콘목록'}\n"
                    f"/소통설정 여성이모티콘 {','.join(FEMALE_GROUP_EMOJIS) or '이모티콘목록'}"
                )
            else:
                parts = activity_settings_argument.split(maxsplit=1)
                setting_key = parts[0].casefold()
                value = parts[1].strip() if len(parts) > 1 else ""
                key_map = {
                    "남성기준": ("activity_male_min", "male_min"),
                    "여성기준": ("activity_female_min", "female_min"),
                    "남성이모티콘": ("activity_male_emojis", "male_emojis"),
                    "여성이모티콘": ("activity_female_emojis", "female_emojis"),
                }
                if setting_key not in key_map or not value:
                    reply_parts.append("❌ 사용법을 확인해 주세요. 예: /소통설정 남성기준 90")
                else:
                    metadata_key, kind = key_map[setting_key]
                    try:
                        if kind.endswith("_min"):
                            if not value.isdigit() or not 1 <= int(value) <= 100000:
                                raise ValueError("기준은 1~100000 사이의 정수여야 합니다.")
                            new_value = int(value)
                        else:
                            emojis = tuple(dict.fromkeys(x.strip() for x in value.split(",") if x.strip()))
                            if not emojis or len(emojis) > 20 or any(len(x) > 16 for x in emojis):
                                raise ValueError("이모티콘은 쉼표로 구분해 1~20개 입력해 주세요.")
                            other = FEMALE_GROUP_EMOJIS if kind == "male_emojis" else MALE_GROUP_EMOJIS
                            if set(emojis) & set(other):
                                raise ValueError("남성/여성 그룹에 중복된 이모티콘을 지정할 수 없어요.")
                            new_value = emojis
                        stored_value = json.dumps(list(new_value), ensure_ascii=False) if kind.endswith("_emojis") else str(new_value)
                        async with db_connect() as db:
                            await db.execute(
                                "INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                                (metadata_key, stored_value),
                            )
                            await db.commit()
                        if kind == "male_min":
                            globals()["MALE_DAILY_MIN_MESSAGES"] = new_value
                        elif kind == "female_min":
                            globals()["FEMALE_DAILY_MIN_MESSAGES"] = new_value
                        elif kind == "male_emojis":
                            globals()["MALE_GROUP_EMOJIS"] = new_value
                        elif kind == "female_emojis":
                            globals()["FEMALE_GROUP_EMOJIS"] = new_value
                        reply_parts.append(f"✅ 소통 설정을 저장했어요.\n{setting_key}: {stored_value if kind.endswith('_emojis') else new_value}")
                    except ValueError as exc:
                        reply_parts.append("설정값을 확인해 주세요. 예: /설정 소통 남성기준 90")
                    except Exception:
                        log.exception("소통 설정 저장 실패")
                        reply_parts.append("설정을 저장하지 못했어요. 다시 시도해 주세요.")
        elif command == "keyword_settings":
            if not can_use_admin_command:
                reply_parts.append("🔒 키워드 설정은 관리자만 사용할 수 있어요.")
            else:
                parts = keyword_settings_argument.split(maxsplit=1)
                if not parts:
                    reply_parts.append("사용법:\n/키워드 설정 안녕 3\n/키워드 목록\n/키워드 삭제 안녕\n/키워드 취소")
                elif parts[0] == "설정" and len(parts) == 2 and len(parts[1].rsplit(maxsplit=1)) == 2:
                    keyword, count_text = parts[1].rsplit(maxsplit=1)
                    keyword = keyword.strip()
                    try:
                        expected = int(count_text)
                        if not keyword or keyword.startswith("/") or len(keyword) > 100:
                            raise ValueError("키워드는 1~100자이며 /로 시작할 수 없어요.")
                        if not 1 <= expected <= 5:
                            raise ValueError("반응 개수는 1~5 사이여야 해요.")
                        async with db_connect() as db:
                            await db.execute("DELETE FROM keyword_setup_sessions WHERE chat_id=? AND admin_user_id=?", (chat_id, user_id))
                            await db.execute("DELETE FROM keyword_setup_items WHERE chat_id=? AND admin_user_id=?", (chat_id, user_id))
                            await db.execute("INSERT INTO keyword_setup_sessions(chat_id,admin_user_id,keyword,expected_count,created_at) VALUES(?,?,?,?,?) ON CONFLICT(chat_id,admin_user_id) DO UPDATE SET keyword=excluded.keyword, expected_count=excluded.expected_count, created_at=excluded.created_at", (chat_id, user_id, keyword, expected, iso_now()))
                            await db.commit()
                        reply_parts.append(f"🛠️ 키워드 '{keyword}' 설정을 시작해요.\n반응 메시지 {expected}개를 차례대로 보내 주세요. 텍스트·사진·LINE 스티커를 지원해요.\n설정 취소: /키워드 취소")
                    except ValueError as exc:
                        reply_parts.append(f"❌ {exc}")
                elif parts[0] == "삭제" and len(parts) == 2:
                    keyword = parts[1].strip()
                    async with db_connect() as db:
                        await db.execute("DELETE FROM keyword_reaction_items WHERE chat_id=? AND keyword=?", (chat_id, keyword))
                        deleted = await db.execute("DELETE FROM keyword_reactions WHERE chat_id=? AND keyword=?", (chat_id, keyword))
                        await db.commit()
                    reply_parts.append(f"🗑️ 키워드 '{keyword}' 설정을 삭제했어요." if deleted.rowcount else f"키워드 '{keyword}' 설정을 찾지 못했어요.")
                elif parts[0] == "목록" and len(parts) == 1:
                    async with db_connect() as db:
                        rows = await (await db.execute("SELECT r.keyword, COUNT(i.id) AS item_count FROM keyword_reactions r LEFT JOIN keyword_reaction_items i ON i.chat_id=r.chat_id AND i.keyword=r.keyword WHERE r.chat_id=? GROUP BY r.keyword ORDER BY r.keyword", (chat_id,))).fetchall()
                    reply_parts.append("📚 등록된 키워드\n" + ("\n".join(f"• {row['keyword']} ({row['item_count']}개)" for row in rows) if rows else "등록된 키워드가 없어요."))
                else:
                    reply_parts.append("❌ 사용법: /키워드 설정 (키워드) (1~5) / /키워드 목록 / /키워드 삭제 (키워드) / /키워드 취소")
        elif command == "low_activity":
            if not can_use_admin_command:
                reply_parts.append("🔒 소통량 관리 명령어는 관리자만 사용할 수 있어요.")
            elif low_activity_offset > 365:
                reply_parts.append("❌ 최대 365일 전까지 조회할 수 있어요.\n예: /소통미달 -7")
            else:
                selected_date, rows = await low_activity_users(chat_id, low_activity_offset)
                raw_chat_id = field(source, "group_id", "groupId", "room_id", "roomId")
                title = f"📉 {selected_date} 소통량 미달 사용자"
                lines = [
                    title, "━━━━━━━━━━━━━━",
                    f"기준: {', '.join(MALE_GROUP_EMOJIS)} 남성 {MALE_DAILY_MIN_MESSAGES:,}개 / {', '.join(FEMALE_GROUP_EMOJIS)} 여성 {FEMALE_DAILY_MIN_MESSAGES:,}개 미만", ""
                ]
                below_threshold = []
                for row in rows:
                    name = await display_name_for(source_type, raw_chat_id, row["user_id"], api)
                    classification = classify_user_group(name)
                    if classification is None:
                        continue
                    group_name, threshold = classification
                    count = int(row["day_count"])
                    if count < threshold:
                        below_threshold.append((row, name, group_name, threshold, count))
                    if len(below_threshold) >= 50:
                        break
                if not below_threshold:
                    lines.append("✅ 확인된 참여자 중 소통량 미달 사용자가 없어요.")
                else:
                    for row, name, group_name, threshold, count in below_threshold:
                        lines.append(
                            f"• {name or row['user_id']} — {count:,}개 / {threshold:,}개 "
                            f"({group_name})"
                        )
                    if len(below_threshold) >= 50:
                        lines.append("\n※ 표시 가능한 최대 50명까지만 보여 줬어요.")
                reply_parts.append("\n".join(lines))
        elif command == "warning_alerts":
            if not can_use_admin_command:
                reply_parts.append("🔒 경고 관리 명령어는 관리자만 사용할 수 있어요.")
            else:
                async with db_connect() as db:
                    rows = await (await db.execute(
                        """SELECT target_id, COUNT(*) AS n FROM moderation_warnings
                           WHERE chat_id=? AND active=TRUE GROUP BY target_id
                           HAVING COUNT(*) >= ? ORDER BY n DESC, target_id LIMIT 50""",
                        (chat_id, WARNING_ALERT_THRESHOLD),
                    )).fetchall()
                raw_chat_id = field(source, "group_id", "groupId", "room_id", "roomId")
                lines = ["🚨 경고 기준 도달 사용자", "━━━━━━━━━━━━━━", f"주의 기준: 경고 {WARNING_ALERT_THRESHOLD}회 이상", ""]
                if not rows:
                    lines.append("현재 기준에 도달한 사용자가 없어요.")
                else:
                    for row in rows:
                        name = await display_name_for(source_type, raw_chat_id, row["target_id"], api)
                        lines.append(f"🚨 {name or row['target_id']} — 경고 {int(row['n'])}회 · 관리자 확인 필요")
                reply_parts.append("\n".join(lines))
        elif command == "warnings":
            if not can_use_admin_command:
                reply_parts.append("🔒 경고 관리 명령어는 관리자만 사용할 수 있어요.")
            elif stripped == "/경고":
                async with db_connect() as db:
                    rows = await (await db.execute(
                        """SELECT target_id, COUNT(*) AS n FROM moderation_warnings
                           WHERE chat_id=? AND active=TRUE GROUP BY target_id ORDER BY n DESC, target_id LIMIT 30""",
                        (chat_id,),
                    )).fetchall()
                if not rows:
                    reply_parts.append("✅ 현재 대화방에 활성 경고가 없어요.")
                else:
                    raw_chat_id = field(source, "group_id", "groupId", "room_id", "roomId")
                    lines = ["⚖️ 현재 대화방 경고 현황", "━━━━━━━━━━━━━━"]
                    for row in rows:
                        name = await display_name_for(source_type, raw_chat_id, row["target_id"], api)
                        count = int(row["n"])
                        marker = " · 🚨 관리자 확인 필요" if count >= WARNING_ALERT_THRESHOLD else ""
                        lines.append(f"• {name or row['target_id']} — {count}회{marker}")
                    reply_parts.append("\n".join(lines))
            else:
                cancel = bool(re.match(r"^/경고\s+취소(?:\s|$)", stripped))
                targets_for_warning = [target for target in targets if target != user_id]
                if len(targets_for_warning) != 1:
                    reply_parts.append("사용법: /경고 @사용자 또는 /경고 취소 @사용자\n대상 사용자를 LINE 멘션으로 지정해 주세요.")
                else:
                    target_id = targets_for_warning[0]
                    if cancel:
                        async with db_connect() as db:
                            row = await (await db.execute(
                                """SELECT id FROM moderation_warnings WHERE chat_id=? AND target_id=? AND active=TRUE
                                   ORDER BY id DESC LIMIT 1""",
                                (chat_id, target_id),
                            )).fetchone()
                            if row:
                                await db.execute(
                                    "UPDATE moderation_warnings SET active=FALSE,cancelled_by=?,cancelled_at=? WHERE id=?",
                                    (user_id, iso_now(), row["id"]),
                                )
                                await db.commit()
                        name = await display_name_for(source_type, field(source, "group_id", "groupId", "room_id", "roomId"), target_id, api)
                        remaining = await warning_count(chat_id, target_id)
                        reply_parts.append(f"{name or target_id} · 경고 {remaining}회 (1회 취소)" if row else f"{name or target_id} · 취소할 경고가 없어요.")
                    else:
                        async with db_connect() as db:
                            await db.execute(
                                "INSERT INTO moderation_warnings(chat_id,target_id,issuer_id,created_at) VALUES(?,?,?,?)",
                                (chat_id, target_id, user_id, iso_now()),
                            )
                            await db.commit()
                        name = await display_name_for(source_type, field(source, "group_id", "groupId", "room_id", "roomId"), target_id, api)
                        count = await warning_count(chat_id, target_id)
                        alert = f"\n🚨 경고 {WARNING_ALERT_THRESHOLD}회 이상: 관리자 확인이 필요해요." if count >= WARNING_ALERT_THRESHOLD else ""
                        reply_parts.append(f"{name or target_id} · 경고 {count}회{alert}")
        elif command == "membership":
            if not can_use_admin_command:
                reply_parts.append("🔒 입퇴장 기록은 관리자만 조회할 수 있어요.")
            else:
                match = re.fullmatch(r"/입퇴장(?:\s+(.+))?", stripped)
                argument = (match.group(1).strip() if match and match.group(1) else "")
                raw_chat_id = field(source, "group_id", "groupId", "room_id", "roomId")
                # /입퇴장 @사용자 형태를 지원한다. LINE의 mention 메타데이터에서
                # 실제 user_id를 가져오므로 표시 이름이나 텍스트의 @문자에 의존하지 않는다.
                if targets and len(targets) > 1 and argument and argument != "전체":
                    reply_parts.append("한 번에 한 명만 멘션해 주세요. 예: /입퇴장 @사용자")
                else:
                    if targets and argument and argument != "전체":
                        target_id = targets[0]
                    else:
                        target_id = None if not argument or argument == "전체" else argument
                    scope_chat_id = None
                    if not argument:
                        async with db_connect() as db:
                            main_room = await (await db.execute(
                                "SELECT value FROM bot_metadata WHERE key=?", ("main_stats_room",)
                            )).fetchone()
                        scope_chat_id = main_room[0] if main_room else None
                        if not scope_chat_id:
                            reply_parts.append("ℹ️ 본방이 설정되지 않았어요. /본방설정으로 지정해 주세요.")
                    if not argument and not scope_chat_id:
                        rows, first_join, last_left = [], None, None
                    else:
                        rows, first_join, last_left = await membership_history(scope_chat_id, target_id, 30)
                    if target_id:
                        name = await display_name_for(source_type, raw_chat_id, target_id, api)
                        lines = [f"👤 {name or target_id}님의 입퇴장 기록", "━━━━━━━━━━━━━━",
                                 f"🌱 첫 입장: {format_datetime(first_join)}",
                                 f"👋 마지막 퇴장: {format_datetime(last_left)}", "",
                                 "📋 최근 기록 · 전체 대화방"]
                    else:
                        lines = ["📋 본방 입퇴장 기록" if not argument else "📋 전체 대화방 입퇴장 기록", "━━━━━━━━━━━━━━",
                                 "최근 기록 30건 · 관리자 전용"]
                    if not rows:
                        lines.append("\n기록이 없어요. 봇이 입퇴장 이벤트를 받기 시작한 이후의 기록만 조회할 수 있어요.")
                    else:
                        now_local = datetime.now(ZoneInfo(TIMEZONE_NAME))
                        rooms = {}
                        for row in rows:
                            rooms.setdefault(row["chat_id"], []).append(row)
                        lines.append(f"조회된 방 {len(rooms)}개 · 기록 {len(rows)}건")
                        for room_rows in rooms.values():
                            room_id = room_rows[0]["chat_id"] or ""
                            room_label = next((r["chat_name"] for r in room_rows if r["chat_name"]), None) or f"대화방 ({room_id[-6:]})"
                            room_label = await group_name_for(room_id, api, force=True, fallback=room_label)
                            lines.extend(["", "━━━━━━━━━━━━━━", f"🏠 {room_label} · {len(room_rows)}건", "━━━━━━━━━━━━━━"])
                            for row in room_rows:
                                member_id = row["user_id"]
                                row_chat_id = row["chat_id"] or ""
                                row_source_type = "room" if row_chat_id.startswith("room:") else "group"
                                row_raw_chat_id = row_chat_id.split(":", 1)[-1]
                                member_name = await display_name_for(
                                    row_source_type, row_raw_chat_id, member_id, api
                                )
                                label = "🟢 입장" if row["event_type"] == "joined" else "🔴 퇴장"
                                try:
                                    event_dt = datetime.fromisoformat(row["occurred_at"])
                                    if event_dt.tzinfo is None:
                                        event_dt = event_dt.replace(tzinfo=timezone.utc)
                                    event_local = event_dt.astimezone(ZoneInfo(TIMEZONE_NAME))
                                    days_ago = max(0, (now_local.date() - event_local.date()).days)
                                    ago_label = "오늘" if days_ago == 0 else "어제" if days_ago == 1 else f"{days_ago}일 전"
                                    time_label = event_local.strftime("%Y.%m.%d %H:%M")
                                except (ValueError, TypeError):
                                    ago_label, time_label = "날짜 확인 불가", format_datetime(row["occurred_at"])
                                lines.extend([
                                    "",
                                    f"{label} · {member_name or '알 수 없는 사용자'}",
                                    f"🕒 {ago_label} · {time_label}",
                                ])
                    if not target_id:
                        lines.append("\n특정 사용자 조회: /입퇴장 사용자ID 또는 /입퇴장 @사용자")
                    if argument or scope_chat_id:
                        reply_parts.append("\n".join(lines)[:MAX_REPLY_CHARS])
        elif command == "db":
            if not can_use_admin_command:
                reply_parts.append("사용 권한이 없어요.")
            else:
                try:
                    download_url = await create_database_export()
                    reply_parts.append(
                        "📦 데이터베이스 내보내기 완료\n"
                        "━━━━━━━━━━━━━━\n"
                        f"🔗 다운로드 링크\n{download_url}\n\n"
                        f"⏳ 링크는 {EXPORT_TTL // 60}분 동안 유효해요.\n"
                        "⚠️ 데이터가 포함된 링크이므로 다른 사람과 공유하지 마세요."
                    )
                except Exception:
                    log.exception("DB JSON 내보내기 실패")
                    reply_parts.append(
                        "❌ 데이터베이스 내보내기에 실패했어요.\n"
                        "잠시 후 다시 시도해 주세요.\n"
                        "문제가 계속되면 관리자에게 문의해 주세요."
                    )

        if not stripped.startswith("/"):
            async with db_connect() as db:
                reaction = await (await db.execute(
                    "SELECT keyword FROM keyword_reactions WHERE chat_id=? AND keyword=?", (chat_id, stripped)
                )).fetchone()
                reaction_items = []
                if reaction:
                    reaction_items = await (await db.execute(
                        "SELECT * FROM keyword_reaction_items WHERE chat_id=? AND keyword=? ORDER BY position LIMIT 5",
                        (chat_id, stripped),
                    )).fetchall()
            if reaction_items:
                outgoing = []
                for item in reaction_items:
                    if item["item_type"] == "text":
                        outgoing.append(TextMessage(text=item["text_content"] or ""))
                    elif item["item_type"] == "sticker":
                        outgoing.append(StickerMessage(package_id=str(item["sticker_package_id"]), sticker_id=str(item["sticker_id"])))
                    elif item["item_type"] == "image":
                        if not PUBLIC_BASE_URL or not item["media_key"]:
                            continue
                        image_url = f"{PUBLIC_BASE_URL}/keyword-media/{item['media_key']}"
                        outgoing.append(ImageMessage(original_content_url=image_url, preview_image_url=image_url))
                if outgoing:
                    await api.reply_message(ReplyMessageRequest(reply_token=event.reply_token, messages=outgoing[:5]))
                    continue

        if ECHO_MESSAGES and not stripped.startswith("/"):
            reply_parts.insert(0, text)

        # On any ordinary user message, include a limited batch of pending mentions.
        if MENTION_NOTIFICATIONS_ENABLED and user_id and not stripped.startswith("/"):
            token, rows = await claim_pending_mentions(chat_id, user_id, MENTION_BATCH_LIMIT)
            if rows:
                claim = (token, [r["id"] for r in rows])
                lines = ["📨 나에게 온 멘션·답장 기록", "━━━━━━━━━━━━━━"]
                for row in rows:
                    sender_name = await display_name_for(
                        source_type,
                        field(source, "group_id", "groupId", "room_id", "roomId"),
                        row["sender_id"], api,
                    )
                    type_label = {"mention": "📌 멘션", "reply": "💬 답장", "all_mention": "📣 전체 멘션"}.get(row["notification_type"], "📨 알림")
                    lines.append(
                        f"\n{type_label}"
                        f"\n👤 보낸 사람: {sender_name or row['sender_id']}"
                        f"\n📝 내용: {row['original_text']}"
                        f"\n🕒 시간: {format_datetime(row['created_at'])}"
                    )
                reply_parts.append("\n".join(lines))

        if not reply_parts:
            # New user greeting is intentionally opt-in to avoid unwanted spam.
            continue
        reply_text = "\n\n".join(reply_parts)[:MAX_REPLY_CHARS]
        try:
            # 모든 응답은 별도 카드/창 없이 일반 LINE 채팅 텍스트로 전송한다.
            outgoing_message = TextMessage(text=reply_text)
            await api.reply_message(ReplyMessageRequest(
                reply_token=event.reply_token,
                messages=[outgoing_message],
            ))
        except Exception:
            log.exception("대화방 %s의 이벤트 %s에 답장하지 못했습니다.", chat_id, event_id)
            if claim:
                await finish_claim(claim[1], claim[0], delivered=False)
            continue
        if claim:
            await finish_claim(claim[1], claim[0], delivered=True)

    return {"status": "ok"}


@app.get("/keyword-media/{media_key}")
async def keyword_media(media_key: str):
    """Serve keyword-response images to LINE through a public HTTPS URL."""
    async with db_connect() as db:
        row = await (await db.execute(
            "SELECT image_data, content_type FROM keyword_reaction_items WHERE media_key=?", (media_key,)
        )).fetchone()
    if not row or not row["image_data"]:
        raise HTTPException(status_code=404, detail="이미지를 찾을 수 없습니다.")
    return Response(content=bytes(row["image_data"]), media_type=row["content_type"] or "image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


@app.post("/admin/cleanup")
async def admin_cleanup(request: Request):
    """Manual retention cleanup; requires X-Admin-Token matching ADMIN_API_TOKEN."""
    authorize(request)
    await cleanup_old_data()
    return {"status": "ok", "retention_days": RETENTION_DAYS}

@app.get("/report-images/{token}", include_in_schema=False)
async def report_image(token: str):
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}",token): raise HTTPException(404)
    async with db_connect() as db:
        row=await (await db.execute("SELECT image_data FROM report_images WHERE token=? AND expires_at>?",(token,int(time.time())))).fetchone()
    if not row: raise HTTPException(404)
    return Response(content=bytes(row[0]),media_type="image/png",headers={"Cache-Control":"private, no-store"})
