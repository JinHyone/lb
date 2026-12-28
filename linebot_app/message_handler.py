from __future__ import annotations

from dataclasses import dataclass, replace
import logging
import re
import json
import secrets
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from fastapi import HTTPException, Request
from linebot.v3.messaging import ReplyMessageRequest, TextMessage, ImageMessage, StickerMessage
from linebot_app import database, reports
from linebot_app.config import settings
from linebot_app.line_client import retry_read
from linebot_app.command_registry import DELEGATION_NAMES, resolve_execution
from linebot_app.command_registry import ParsedCommand, parse_command, normalize_command, analysis_period
from linebot_app.services import group_name_for
from linebot_app.database import db_connect
from linebot_app.line_utils import field, iso_now, mention_targets, source_identity, utc_now
from linebot_app.services import (claim_pending_mentions, finish_claim, low_activity_users, current_member_ids, verified_members,
    membership_history, record_event, statistics, set_main_stats_room, warning_count, cancel_latest_warning)
from linebot_app.exporters import create_database_export

log = logging.getLogger("linebot")
ADMIN_USER_IDS = set(settings.admin_user_ids)
ECHO_MESSAGES = settings.echo_messages
TIMEZONE_NAME = settings.timezone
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
ROLE_EMOJIS = {
    # 역할 이모티콘은 코드 기본값을 두지 않고 운영자가 /역할설정으로 지정한다.
    "방장": "",
    "관리자": "",
    "부방장": "",
    "인증자": "",
    "여자": "",
    "남자미클": "",
    "남자노미클": "",
}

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
        "👥 해당 날짜 활동 순위",
    ]
    if not stats["top"]:
        lines.append("표시할 순위가 없어요.")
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



async def handle_message(request: Request, event, api):
    source = event.source
    message = event.message
    user_id, chat_id, source_type = source_identity(source)
    if not chat_id:
        log.info("대화방 식별 정보가 없어 이벤트를 건너뜁니다.")
        return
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
        return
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

    parsed = parse_command(stripped)
    command = parsed.name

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
            if not isinstance(role_permissions, dict):
                role_permissions = {}
        except (TypeError, ValueError):
            role_permissions = {}
    command_permissions = sorted({key for role in matched_roles for key in role_permissions.get(role, [])})
    from linebot_app.permissions import load_access
    async with db_connect() as db:
        access_rules = await load_access(db, matched_roles, user_id)

    # Setup messages are bound to the initiating user and room, and permission is rechecked.
    from linebot_app.command_registry import allowed
    if user_id and (not text or not stripped.startswith("/")) and allowed(
        "keyword_settings", admin=elevated_admin, granted=command_permissions, access=access_rules
    ):
        from linebot_app.keyword_reactions import consume_setup
        setup_reply = await consume_setup(request, message, chat_id, user_id, permitted=True)
        if setup_reply:
            await send_response(api, event, text_parts=[setup_reply], suppress_errors=True,
                                chat_id=chat_id, event_id=event_id)
            return

    if message_type != "text" or not text:
        return

    context = CommandContext(
        api=api,
        event=event,
        source=source,
        source_type=source_type,
        raw_chat_id=raw_chat_id,
        chat_id=chat_id,
        user_id=user_id,
        stripped=stripped,
        targets=targets,
        parsed=parsed,
        sender_display_name=sender_display_name,
        elevated_admin=elevated_admin,
        command_permissions=command_permissions,
        role_permissions=role_permissions,
        owner_role=owner_role,
        manager_role=manager_role,
        reply_parts=reply_parts,
        claim=claim,
        access_rules=access_rules,
    )
    result = await execute_command(context)
    claim = result.claim
    if result.messages:
        await send_response(api, event, result.messages, claim=claim,
                            suppress_errors=result.suppress_errors, chat_id=chat_id, event_id=event_id)
        return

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
                await send_response(api, event, outgoing[:5])
                return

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
        return
    await send_response(api, event, text_parts=reply_parts, claim=claim,
                        suppress_errors=True, chat_id=chat_id, event_id=event_id)


async def send_response(api, event, messages=(), *, text_parts=(), claim=None,
                        suppress_errors=False, chat_id=None, event_id=None):
    """Single reply boundary; acknowledge mention claims only after delivery."""
    try:
        outgoing = list(messages)
        if text_parts:
            outgoing.append(TextMessage(text="\n\n".join(text_parts)[:MAX_REPLY_CHARS]))
        if not outgoing:
            return
        if len(outgoing) > 5:
            raise ValueError("LINE reply supports at most five messages")
        await api.reply_message(ReplyMessageRequest(reply_token=event.reply_token, messages=outgoing))
    except Exception:
        if claim:
            await finish_claim(claim[1], claim[0], delivered=False)
        if not suppress_errors:
            raise
        log.exception("대화방 %s의 이벤트 %s에 답장하지 못했습니다.", chat_id, event_id)
        return
    if claim:
        await finish_claim(claim[1], claim[0], delivered=True)


@dataclass(frozen=True, slots=True, kw_only=True)
class CommandContext:
    """Per-message command inputs; reply_parts is intentionally shared with the caller."""
    api: object
    event: object
    source: object
    source_type: str | None
    raw_chat_id: str | None
    chat_id: str
    user_id: str | None
    stripped: str
    targets: list[str]
    parsed: ParsedCommand
    sender_display_name: str | None
    elevated_admin: bool
    command_permissions: list[str]
    role_permissions: dict
    owner_role: bool
    manager_role: bool
    reply_parts: list[str]
    claim: tuple[str, list[int]] | None
    warning_amount: int = 1
    warning_reason: str = ""
    access_rules: dict | None = None


@dataclass(frozen=True, slots=True)
class CommandResult:
    claim: tuple[str, list[int]] | None = None
    messages: tuple[object, ...] = ()
    suppress_errors: bool = False


async def execute_command(context: CommandContext) -> CommandResult:
    """Authorize and dispatch; return a response plan and pending mention claim."""
    command = context.parsed.name
    route, denial = resolve_execution(command, admin=context.elevated_admin, granted=context.command_permissions, access=getattr(context, "access_rules", None), text=context.stripped)
    if denial:
        context.reply_parts.append(denial)
        return CommandResult(claim=context.claim)
    if command is None and context.stripped.startswith("/"):
        from linebot_app.command_registry import usage_for
        usage = usage_for(context.stripped, admin=context.elevated_admin, granted=context.command_permissions, access=getattr(context, "access_rules", None))
        if usage:
            context.reply_parts.append(usage)
        return CommandResult(claim=context.claim)
    if command == "warnings" and "|" in context.stripped:
        from linebot_app.warning_options import parse_warning_options
        try:
            target, amount, reason = parse_warning_options(context.stripped)
            if target.split(maxsplit=2)[1] in {"조회", "검색"}:
                raise ValueError("조회와 검색에는 개수·사유를 사용할 수 없어요.")
        except (ValueError, IndexError) as exc:
            context.reply_parts.append(str(exc) if isinstance(exc, ValueError) else "대상을 입력해 주세요.")
            return CommandResult(claim=context.claim)
        context = replace(context, stripped=target, warning_amount=amount, warning_reason=reason)
    # Resolve search selections only after the original permission check.
    from linebot_app.command_registry import search_target_number
    number = search_target_number(command, context.stripped)
    if number is not None and not context.targets:
        from linebot_app.services import selected_user
        selected = await selected_user(context.chat_id, context.user_id, number)
        if not selected:
            context.reply_parts.append("검색 번호가 없거나 만료됐어요. /검색 닉네임으로 다시 검색해 주세요.")
            return CommandResult(claim=context.claim)
        context = replace(context, targets=[selected['user_id']])
    # Warning search is read-only and uses the same caller/room-scoped results.
    warning_arg = context.stripped.partition(" ")[2].strip() if command == "warnings" else ""
    search_query = None
    if command == "warnings":
        if warning_arg == "검색":
            search_query = ""
        elif warning_arg.startswith("검색 "):
            search_query = warning_arg.partition(" ")[2].strip()
    if search_query is not None:
        from linebot_app.services import search_users, remember_results
        from linebot_app.target_search import format_results
        if not search_query:
            context.reply_parts.append("사용법 /경고 닉네임")
            return CommandResult(claim=context.claim)
        found = await search_users(search_query)
        await remember_results(context.chat_id, context.user_id, found)
        context.reply_parts.append(format_results(found) if found else "검색 결과가 없어요.")
        return CommandResult(claim=context.claim)
    # Resolve free-text names only in explicit target slots.
    if command in {"user_report", "nickname_report", "stats user", "membership", "warnings"} and not context.targets:
        from linebot_app.target_search import resolve_name, format_results, chosen
        head, _, arg = context.stripped.partition(" ")
        query = arg.strip()
        if command == "warnings":
            if query.startswith(("조회 ", "취소 ")):
                query = query.split(maxsplit=1)[1].strip()
            elif query in {"조회", "취소"}:
                query = ""
        elif command == "membership" and query == "전체":
            query = ""
        if query and not query.startswith("@") and not query.isdigit():
            if query == "선택":
                async with db_connect() as db:
                    selected = await chosen(db, context.chat_id, context.user_id)
                matches = []
            else:
                selected, matches = await resolve_name(context.chat_id, context.user_id, query)
            if selected:
                context = replace(context, targets=[selected["user_id"]])
            else:
                if command == "warnings" and matches:
                    cancel = context.stripped.startswith("/경고 취소 ")
                    lookup = context.stripped.startswith("/경고 조회 ")
                    prefix = "/경고 취소" if cancel else "/경고 조회" if lookup else "/경고"
                    context.reply_parts.append("\n".join([
                        "대상이 여러 명이에요. 번호로 선택해 주세요.",
                        *[f"{i}. {r['display_name'] or '이름 미확인'} · {(r['last_seen'] or '')[:10]}"
                          for i, r in enumerate(matches[:20], 1)],
                        f"예: {prefix} 1" + (f" | {context.warning_amount} | {context.warning_reason}"
                            if context.warning_reason else f" | {context.warning_amount}" if context.warning_amount != 1 else ""),
                        *(["닉네임을 더 구체적으로 입력해 주세요."] if len(matches) > 20 else [])
                    ]))
                else:
                    context.reply_parts.append(format_results(matches) if matches else "대상을 찾지 못했거나 검색 선택이 만료됐어요.")
                return CommandResult(claim=context.claim)
    from linebot_app.cooldowns import cooldown_command, acquire, release
    cooldown = cooldown_command(context.stripped)
    ticket = None
    if cooldown and context.user_id and not context.elevated_admin:
        async with db_connect() as db:
            remaining, ticket = await acquire(db, context.user_id, cooldown)
        if remaining:
            context.reply_parts.append(f"⏳ /{cooldown}은 {remaining // 60}분 {remaining % 60}초 후 다시 사용할 수 있어요.")
            return CommandResult(claim=context.claim)
    handler = COMMAND_HANDLERS.get(route)
    if handler is None:
        return CommandResult(claim=context.claim)
    try:
        return await handler(context)
    except Exception:
        if ticket:
            async with db_connect() as db:
                await release(db, ticket)
        raise


async def _command_nickname_generate(context):
    from linebot_app.nickname_generator import generate_nickname
    try:
        context.reply_parts.append(generate_nickname(context.stripped.partition(" ")[2], ROLE_EMOJIS))
    except ValueError as exc:
        context.reply_parts.append(str(exc))
    return CommandResult(claim=context.claim)


async def _command_cooldown_settings(context):
    from linebot_app.cooldowns import settings_for, set_duration
    args = context.stripped.split()
    async with db_connect() as db:
        values = await settings_for(db)
        if len(args) == 1:
            context.reply_parts.append("\n".join(["명령어 쿨타임", *[
                f"/{key} · {seconds / 60:g}분" if seconds else f"/{key} · 제한 없음"
                for key, seconds in values.items()],
                "변경 /쿨타임설정 내정보 60 (분), 해제 /쿨타임설정 내정보 해제"]))
        else:
            key = " ".join(args[1:-1]).lstrip("/")
            value = args[-1]
            if key not in values or not (value == "해제" or (value.isascii() and value.isdigit() and int(value) <= 10080)):
                context.reply_parts.append("사용법 /쿨타임설정 내정보 60 (분) 또는 /쿨타임설정 내정보 해제")
            else:
                seconds = 0 if value == "해제" else int(value) * 60
                await set_duration(db, key, seconds)
                context.reply_parts.append(f"/{key} 쿨타임을 {'해제했어요' if not seconds else str(seconds//60)+'분으로 설정했어요'}.")
    return CommandResult(claim=context.claim)


async def _command_search_select(context):
    from linebot_app.target_search import choose
    arg = context.stripped.partition(" ")[2]
    if not arg.isascii() or not arg.isdigit() or len(arg) > 2:
        context.reply_parts.append("사용법 /선택 번호")
    else:
        async with db_connect() as db:
            row = await choose(db, context.chat_id, context.user_id, int(arg))
            context.reply_parts.append(f"{row['display_name'] or '이름 미확인'} 선택 · /경고 선택 또는 /유저 선택" if row else "검색 결과가 만료됐어요.")
    return CommandResult(claim=context.claim)


async def _command_personal(context: CommandContext) -> CommandResult:
    user_id = context.user_id
    stripped = context.stripped
    sender_display_name = context.sender_display_name
    reply_parts = context.reply_parts
    claim = context.claim
    if stripped.split()[0] == "/닉":
        from linebot_app.nickname_generator import generate_nickname
        try:
            nickname = generate_nickname(stripped.partition(" ")[2], ROLE_EMOJIS)
            reply_parts.append(nickname)
        except ValueError as exc:
            reply_parts.append(str(exc))
        return CommandResult(claim=claim)
    if stripped.split()[0] in {"/성장", "/키워드분석"}:
        from linebot_app.fun_reports import report
        from linebot_app.image_reports import message, payload
        if stripped.split()[0] == "/키워드분석":
            import asyncio
            try:
                data = await asyncio.wait_for(report(stripped, user_id, sender_display_name, context.api), timeout=20)
                if data is not None:
                    return CommandResult(claim=claim, messages=(await asyncio.wait_for(message(payload("fun", data)), timeout=8),))
            except asyncio.TimeoutError:
                log.warning("키워드 분석 응답 시간 초과: %s", stripped)
                reply_parts.append("키워드 분석 시간 초과 · /키워드분석 어제로 재시도해 주세요.")
                return CommandResult(claim=claim)
            except Exception:
                log.exception("키워드 분석 실패: %s", stripped)
                reply_parts.append("키워드 분석 오류가 발생했어요.")
                return CommandResult(claim=claim)
        else:
            data = await report(stripped, user_id, sender_display_name, context.api)
        if data is None:
            reply_parts.append("본방을 먼저 설정해 주세요.")
            return CommandResult(claim=claim)
        return CommandResult(claim=claim, messages=(await message(payload("fun", data)),))
    from linebot_app.personal import personal_response
    response_text, outgoing = await personal_response(stripped, user_id, minimum_messages_for_name(sender_display_name), sender_display_name, member_ids=await verified_members(context.api) if stripped in {"/내순위", "/레벨순위", "/내정보", "/레벨"} else None)
    if outgoing is not None:
        return CommandResult(claim=claim, messages=(outgoing,))
    reply_parts.append(response_text)
    return CommandResult(claim=claim)


async def _command_settings_overview(context: CommandContext) -> CommandResult:
    api = context.api
    stripped = context.stripped
    reply_parts = context.reply_parts
    claim = context.claim
    if stripped not in {"/설정", "/설정 본방 확인", "/설정 주간보고 확인"}:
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
        else: reply_parts.append(f"봇 설정\n본방: {main_name}\n관리자방: {admin_name}\n자동 주간 보고: {'켜짐' if enabled == 'true' else '꺼짐'}")
    return CommandResult(claim=claim)


async def _command_user_search(context: CommandContext) -> CommandResult:
    chat_id = context.chat_id
    user_id = context.user_id
    stripped = context.stripped
    reply_parts = context.reply_parts
    claim = context.claim
    from linebot_app.services import search_users, remember_results
    if stripped == "/검색 최근":
        from linebot_app.target_search import recent, format_results
        async with db_connect() as db:
            found = await recent(db, chat_id, user_id)
        reply_parts.append(format_results(found) if found else "최근 검색 결과가 없거나 만료됐어요.")
    elif not stripped.partition(" ")[2]: reply_parts.append("사용법: /검색 닉네임")
    else:
        found = await search_users(stripped.partition(" ")[2])
        await remember_results(chat_id,user_id,found)
        reply_parts.append("\n".join(["닉네임 검색 · 5분간 태그 대신 번호 사용\n예: /유저 1, /닉변 1, /통계 1, /입퇴장 1, /경고 1, /경고 취소 1 (기존 권한 적용)", *[f"{i}. {r['display_name'] or '이름 미확인'} · {r['last_seen'][:10]}" for i,r in enumerate(found[:20],1)], *(["검색어를 더 구체적으로 입력해 주세요."] if len(found)>20 else [])]) if found else "검색 결과가 없어요.")
    return CommandResult(claim=claim)


async def _command_reports(context: CommandContext) -> CommandResult:
    api = context.api
    source_type = context.source_type
    raw_chat_id = context.raw_chat_id
    chat_id = context.chat_id
    user_id = context.user_id
    stripped = context.stripped
    targets = context.targets
    command = context.parsed.name
    reply_parts = context.reply_parts
    claim = context.claim
    payload = None
    if command == "admin_report_room":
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
        from linebot_app.services import selected_user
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
        else: payload = await reports.weekly(main,await group_name_for(main,api) or "본방", analysis_period(stripped), member_ids=await verified_members(api,main))
    else:
        reply_parts.append("사용법: /분석 [지난주/이번주/한달] 또는 /분석 시간대 [일수]")
    if payload:
        try:
            outgoing = await reports.message(payload)
        except Exception:
            log.exception("이미지 보고서 생성 실패")
            return CommandResult(claim=claim)
        return CommandResult(claim=claim, messages=(outgoing,), suppress_errors=True)
    return CommandResult(claim=claim)


async def _command_main_room_settings(context: CommandContext) -> CommandResult:
    source_type = context.source_type
    chat_id = context.chat_id
    main_room_settings_argument = context.parsed.main_room_settings_argument
    reply_parts = context.reply_parts
    claim = context.claim
    if source_type not in {"group", "room"}:
        reply_parts.append("❌ 그룹 또는 오픈채팅방에서만 본방을 설정할 수 있어요.")
    elif main_room_settings_argument == "해제":
        await set_main_stats_room(None)
        reply_parts.append("본방 설정을 해제했어요.")
    elif main_room_settings_argument:
        reply_parts.append("사용법: /설정 본방 [해제]")
    else:
        await set_main_stats_room(chat_id)
        reply_parts.append("본방으로 설정했어요.")
    return CommandResult(claim=claim)


async def _command_help(context: CommandContext) -> CommandResult:
    stripped = context.stripped
    elevated_admin = context.elevated_admin
    command_permissions = context.command_permissions
    reply_parts = context.reply_parts
    claim = context.claim
    from linebot_app.command_registry import build_help
    from linebot_app.cooldowns import settings_for
    cooldowns = None
    if stripped.partition(" ")[2] == "개인":
        async with db_connect() as db:
            cooldowns = await settings_for(db)
    reply_parts.append(build_help(
        f"{configured_group_emoji_label()} · 남성 {MALE_DAILY_MIN_MESSAGES}개 / 여성 {FEMALE_DAILY_MIN_MESSAGES}개",
        admin=elevated_admin, granted=command_permissions, section=stripped.partition(" ")[2], cooldowns=cooldowns, access=context.access_rules
    ))
    return CommandResult(claim=claim)


async def _command_stats_user(context: CommandContext) -> CommandResult:
    api = context.api
    source_type = context.source_type
    raw_chat_id = context.raw_chat_id
    targets = context.targets
    reply_parts = context.reply_parts
    claim = context.claim
    if len(targets) != 1:
        reply_parts.append(
            "❌ 조회할 사용자를 정확히 한 명 멘션해 주세요.\n"
            "사용법: /통계 @사용자 또는 /통계 번호"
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
    return CommandResult(claim=claim)


async def _command_stats_summary(context: CommandContext) -> CommandResult:
    api = context.api
    source = context.source
    source_type = context.source_type
    raw_chat_id = context.raw_chat_id
    command = context.parsed.name
    stats_day_offset = context.parsed.stats_day_offset
    reply_parts = context.reply_parts
    claim = context.claim
    raw_chat_id = field(source, "group_id", "groupId", "room_id", "roomId")
    offset = stats_day_offset if command == "stats day" else 0
    if offset > 365:
        reply_parts.append("❌ 최대 365일 전까지 조회할 수 있어요.\n예: /통계 -7")
    else:
        label = "본방 누적 통계" if command != "stats day" else f"본방 {offset}일 전 통계"
        reply_parts.append(await format_stats(
            label, await statistics(None, offset, await verified_members(api)), source_type, raw_chat_id, api
        ))
    return CommandResult(claim=claim)


async def _command_stats_all(context: CommandContext) -> CommandResult:
    api = context.api
    reply_parts = context.reply_parts
    claim = context.claim
    reply_parts.append(await format_stats("전체 통계", await statistics(member_ids=await verified_members(api)), "user", None, api))
    return CommandResult(claim=claim)


async def _command_stats_me(context: CommandContext) -> CommandResult:
    api = context.api
    source = context.source
    source_type = context.source_type
    raw_chat_id = context.raw_chat_id
    user_id = context.user_id
    reply_parts = context.reply_parts
    claim = context.claim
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
    return CommandResult(claim=claim)


async def _command_mentions(context: CommandContext) -> CommandResult:
    api = context.api
    source = context.source
    source_type = context.source_type
    raw_chat_id = context.raw_chat_id
    chat_id = context.chat_id
    user_id = context.user_id
    reply_parts = context.reply_parts
    claim = context.claim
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
    return CommandResult(claim=claim)


async def _command_welcome_settings(context: CommandContext) -> CommandResult:
    chat_id = context.chat_id
    welcome_settings_argument = context.parsed.welcome_settings_argument
    reply_parts = context.reply_parts
    claim = context.claim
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
            "/환영설정 켜기 · /환영설정 끄기\n"
            "/환영설정 문구 {이름}님, 환영합니다!\n"
            "/환영설정 초기화"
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
    return CommandResult(claim=claim)


async def _command_role_settings(context: CommandContext) -> CommandResult:
    parsed = context.parsed
    reply_parts = context.reply_parts
    claim = context.claim
    if not parsed.role_settings_argument:
        lines = ["역할별 이름 이모티콘 설정", "━━━━━━━━━━━━━━"]
        lines.extend(f"• {role}: {emoji or '미설정'}" for role, emoji in ROLE_EMOJIS.items())
        lines.append("\n설정 방법: /역할설정 직급 이모티콘")
        lines.append("초기화 방법: /역할설정 직급 초기화")
        reply_parts.append("\n".join(lines))
    else:
        parts = parsed.role_settings_argument.split(maxsplit=1)
        role_aliases = {
            "방장": "방장", "관리자": "관리자", "부방장": "부방장", "인증자": "인증자", "여자": "여자",
            "남자미클": "남자미클", "남자노미클": "남자노미클",
        }
        role = role_aliases.get(parts[0])
        if not role or len(parts) != 2:
            reply_parts.append(
                "❌ 형식이 올바르지 않아요. 예: /역할설정 방장 (원하는 이모티콘)\n"
                "가능한 역할: 방장, 관리자, 부방장, 인증자, 여자, 남자미클, 남자노미클"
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
    return CommandResult(claim=claim)


async def _command_permission_settings(context: CommandContext) -> CommandResult:
    from linebot_app.permissions import ASSIGNABLE_ROLES, command_catalog, parse_access_edit, set_access, list_access
    reply = context.reply_parts
    args = context.parsed.permission_settings_argument.strip()
    if args == "목록":
        reply.append("설정 가능한 명령어 · " + ", ".join(sorted(command_catalog())))
        return CommandResult(claim=context.claim)
    if not args:
        reply.append("\n".join([
            "명령어 권한 설정",
            "/권한설정 역할 인증자 경고 허용",
            "/권한설정 개인 @사용자 내정보 차단",
            "/권한설정 개인 @사용자 내정보 기본",
            "/권한설정 역할 인증자 — 설정 조회",
            "/권한설정 개인 @사용자 — 설정 조회",
            "/권한설정 목록 — 명령어 목록",
        ]))
        return CommandResult(claim=context.claim)
    if args.startswith(("역할 ", "개인 ")) and len(args.split()) == 2:
        scope, subject = args.split(maxsplit=1)
        if scope == "역할" and subject not in ASSIGNABLE_ROLES:
            reply.append("설정 가능한 직급을 입력해 주세요.")
            return CommandResult(claim=context.claim)
        if scope == "개인" and context.targets:
            if len(context.targets) != 1:
                reply.append("사용자를 한 명만 태그해 주세요.")
                return CommandResult(claim=context.claim)
            subject = context.targets[0]
        rows = await list_access("role" if scope == "역할" else "user", subject)
        labels = {value: name for name, value in command_catalog().items()}
        reply.append("\n".join(["명령어 권한 예외", *[
            f"• {labels.get(row['command'], row['command'])} · {'허용' if row['enabled'] else '차단'}"
            for row in rows
        ]]) if rows else "별도 권한 설정이 없어요.")
        return CommandResult(claim=context.claim)
    try:
        subject_part, command_name, command_key, action = parse_access_edit(args)
        if subject_part.startswith("개인 "):
            scope = "user"
            subject = subject_part[3:].strip()
            if context.targets:
                if len(context.targets) != 1:
                    raise ValueError("사용자를 한 명만 태그해 주세요.")
                subject = context.targets[0]
        else:
            scope = "role"
            subject = subject_part.removeprefix("역할 ").strip()
            if subject not in ASSIGNABLE_ROLES:
                raise ValueError("설정 가능한 직급을 입력해 주세요.")
        await set_access(scope, subject, command_key, {"허용": True, "차단": False, "기본": None}[action])
        reply.append(f"{'개인' if scope == 'user' else subject} · /{command_name} · {action} 적용")
    except (ValueError, IndexError) as exc:
        reply.append(str(exc) + "\n사용법 /권한설정 역할 인증자 경고 허용")
    return CommandResult(claim=context.claim)


async def _command_activity_settings(context: CommandContext) -> CommandResult:
    activity_settings_argument = context.parsed.activity_settings_argument
    reply_parts = context.reply_parts
    claim = context.claim
    if not activity_settings_argument:
        reply_parts.append(
            "⚙️ 현재 소통 기준 설정\n━━━━━━━━━━━━━━\n"
            f"남성 이모티콘: {', '.join(MALE_GROUP_EMOJIS)}\n"
            f"남성 하루 기준: {MALE_DAILY_MIN_MESSAGES}개\n\n"
            f"여성 이모티콘: {', '.join(FEMALE_GROUP_EMOJIS)}\n"
            f"여성 하루 기준: {FEMALE_DAILY_MIN_MESSAGES}개\n\n"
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
    return CommandResult(claim=claim)


async def _command_keyword_settings(context: CommandContext) -> CommandResult:
    chat_id = context.chat_id
    user_id = context.user_id
    keyword_settings_argument = context.parsed.keyword_settings_argument
    reply_parts = context.reply_parts
    claim = context.claim
    if not user_id:
        reply_parts.append("사용자 정보를 확인할 수 없어요.")
        return CommandResult(claim=claim)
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
                async with db.conn.transaction():
                    await db.execute("DELETE FROM keyword_setup_sessions WHERE chat_id=? AND admin_user_id=?", (chat_id, user_id))
                    await db.execute("DELETE FROM keyword_setup_items WHERE chat_id=? AND admin_user_id=?", (chat_id, user_id))
                    await db.execute("INSERT INTO keyword_setup_sessions(chat_id,admin_user_id,keyword,expected_count,created_at) VALUES(?,?,?,?,?)", (chat_id, user_id, keyword, expected, iso_now()))
            reply_parts.append(f"🛠️ 키워드 '{keyword}' 설정\n텍스트·사진·스티커 {expected}개를 보내 주세요.\n설정 취소: /키워드 취소")
        except ValueError as exc:
            reply_parts.append(f"❌ {exc}")
    elif parts == ["취소"]:
        from linebot_app.keyword_reactions import cancel_setup
        await cancel_setup(chat_id, user_id)
        reply_parts.append("키워드 설정을 취소했어요.")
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
        reply_parts.append("사용법 /키워드 설정 [키워드] [1~5] · /키워드 목록 · /키워드 삭제 [키워드] · /키워드 취소")
    return CommandResult(claim=claim)


async def verified_member_name(source_type, raw_chat_id, user_id, api):
    """Never use cached names as evidence of current group membership."""
    try:
        method = api.get_group_member_profile if source_type == "group" else api.get_room_member_profile
        profile = await retry_read(lambda: method(raw_chat_id, user_id))
        return field(profile, "display_name", "displayName")
    except Exception as exc:
        if str(getattr(exc, "status", "")) == "404":
            return None
        raise


async def _command_low_activity(context: CommandContext) -> CommandResult:
    api = context.api
    low_activity_offset = context.parsed.low_activity_offset
    reply_parts = context.reply_parts
    claim = context.claim
    if low_activity_offset > 365:
        reply_parts.append("❌ 최대 365일 전까지 조회할 수 있어요.\n예: /소통미달 -7")
    else:
        async with db_connect() as db:
            main = await reports.meta(db, "main_stats_room")
        if not main:
            reply_parts.append("본방을 먼저 설정해 주세요. (/설정 본방)")
            return CommandResult(claim=claim)
        source_type, _, raw_chat_id = main.partition(":")
        member_ids = await current_member_ids(main, api)
        selected_date, rows = await low_activity_users(main, low_activity_offset, member_ids)
        title = f"📉 {selected_date} 본방 소통량 미달 사용자"
        lines = [
            title, "━━━━━━━━━━━━━━",
            f"기준: {', '.join(MALE_GROUP_EMOJIS)} 남성 {MALE_DAILY_MIN_MESSAGES:,}개 / {', '.join(FEMALE_GROUP_EMOJIS)} 여성 {FEMALE_DAILY_MIN_MESSAGES:,}개 미만", ""
        ]
        below_threshold = []
        current_ids = None if member_ids is None else set(member_ids)
        for row in rows:
            if current_ids is not None and row["user_id"] not in current_ids:
                continue
            try:
                if current_ids is None:
                    name = await verified_member_name(source_type, raw_chat_id, row["user_id"], api)
                else:
                    name = await display_name_for(source_type, raw_chat_id, row["user_id"], api)
            except Exception:
                log.exception("소통미달 참여자 확인 실패")
                reply_parts.append("소통미달 조회에 실패했어요. 잠시 후 다시 시도해 주세요.")
                return CommandResult(claim=claim)
            if not name:
                continue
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
    return CommandResult(claim=claim)


async def _command_warning_alerts(context: CommandContext) -> CommandResult:
    api = context.api
    reply_parts = context.reply_parts
    claim = context.claim
    async with db_connect() as db:
        chat_id = await reports.meta(db, "main_stats_room")
    if not chat_id:
        reply_parts.append("본방을 먼저 설정해 주세요. (/설정 본방)")
        return CommandResult(claim=claim)
    source_type, _, raw_chat_id = chat_id.partition(":")
    async with db_connect() as db:
        rows = await (await db.execute(
            """SELECT target_id, COUNT(*) AS n FROM moderation_warnings
               WHERE chat_id=? AND active=TRUE GROUP BY target_id
               HAVING COUNT(*) >= ? ORDER BY n DESC, target_id LIMIT 50""",
            (chat_id, WARNING_ALERT_THRESHOLD),
        )).fetchall()
    lines = [f"본방 경고주의 · {WARNING_ALERT_THRESHOLD}회 이상"]
    if not rows:
        lines.append("대상 없음")
    else:
        for row in rows:
            name = await display_name_for(source_type, raw_chat_id, row["target_id"], api)
            lines.append(f"• {name or row['target_id']} · 경고 {int(row['n'])}회")
    reply_parts.append("\n".join(lines))
    return CommandResult(claim=claim)


async def _command_warnings(context: CommandContext) -> CommandResult:
    api = context.api
    user_id = context.user_id
    stripped = context.stripped
    targets = context.targets
    reply_parts = context.reply_parts
    claim = context.claim
    async with db_connect() as db:
        chat_id = await reports.meta(db, "main_stats_room")
    if not chat_id:
        reply_parts.append("본방을 먼저 설정해 주세요. (/설정 본방)")
        return CommandResult(claim=claim)
    source_type, _, raw_chat_id = chat_id.partition(":")
    if stripped.startswith("/경고 취소 ") and len(targets) != 1:
        reply_parts.append("사용법 /경고 취소 @사용자, /경고 취소 번호 또는 /경고 취소 닉네임")
        return CommandResult(claim=claim)
    if stripped.startswith("/경고 조회 ") and len(targets) != 1:
        reply_parts.append("사용법 /경고 조회 닉네임 또는 /경고 조회 번호")
        return CommandResult(claim=claim)
    if stripped.startswith("/경고 조회 ") and len(targets) == 1:
        count = await warning_count(chat_id, targets[0])
        name = await display_name_for(source_type, raw_chat_id, targets[0], api)
        async with db_connect() as db:
            recent = await (await db.execute(
                """SELECT reason,created_at FROM moderation_warnings WHERE chat_id=? AND target_id=?
                   AND active=TRUE ORDER BY id DESC LIMIT 10""", (chat_id, targets[0])
            )).fetchall()
        reply_parts.append("\n".join([f"{name or targets[0]} · 본방 경고 {count}회",
            *[f"• {r['created_at'][:10]} · {r['reason'] or '사유 미기록'}" for r in recent]]))
        return CommandResult(claim=claim)
    if stripped == "/경고":
        async with db_connect() as db:
            rows = await (await db.execute(
                """SELECT target_id, COUNT(*) AS n FROM moderation_warnings
                   WHERE chat_id=? AND active=TRUE GROUP BY target_id ORDER BY n DESC, target_id LIMIT 30""",
                (chat_id,),
            )).fetchall()
        if not rows:
            reply_parts.append("✅ 본방에 활성 경고가 없어요.")
        else:
            lines = ["⚖️ 본방 경고 현황", "━━━━━━━━━━━━━━"]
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
            reply_parts.append("사용법: /경고 @사용자 또는 /경고 번호 또는 /경고 닉네임\n취소: /경고 취소 @사용자 또는 /경고 취소 번호 또는 /경고 취소 닉네임")
        else:
            target_id = targets_for_warning[0]
            if context.warning_amount != 1 or context.warning_reason:
                from linebot_app.services import issue_warnings, cancel_warnings
                amount, reason = context.warning_amount, context.warning_reason
                async with db_connect() as db:
                    if cancel:
                        changed = await cancel_warnings(db, chat_id, target_id, user_id, iso_now(), amount, reason)
                    else:
                        changed = await issue_warnings(db, chat_id, target_id, user_id, iso_now(), amount, reason)
                if len(changed) != amount:
                    reply_parts.append("취소할 경고 개수가 부족해요. 변경하지 않았어요.")
                    return CommandResult(claim=claim)
                name = await display_name_for(source_type, raw_chat_id, target_id, api)
                count = await warning_count(chat_id, target_id)
                alert = f"\n🚨 경고 {WARNING_ALERT_THRESHOLD}회 이상: 관리자 확인이 필요해요." if not cancel and count >= WARNING_ALERT_THRESHOLD else ""
                reply_parts.append(f"{name or target_id} · {amount}회 {'취소' if cancel else '부여'} · 경고 {count}회"
                                    + (f"\n사유 · {reason}" if reason else "") + alert)
            elif cancel:
                async with db_connect() as db:
                    row = await cancel_latest_warning(db, chat_id, target_id, user_id, iso_now())
                name = await display_name_for(source_type, raw_chat_id, target_id, api)
                remaining = await warning_count(chat_id, target_id)
                reply_parts.append(f"{name or target_id} · 경고 {remaining}회 (1회 취소)" if row else f"{name or target_id} · 취소할 경고가 없어요.")
            else:
                async with db_connect() as db:
                    await db.execute(
                        "INSERT INTO moderation_warnings(chat_id,target_id,issuer_id,created_at) VALUES(?,?,?,?)",
                        (chat_id, target_id, user_id, iso_now()),
                    )
                    await db.commit()
                name = await display_name_for(source_type, raw_chat_id, target_id, api)
                count = await warning_count(chat_id, target_id)
                alert = f"\n🚨 경고 {WARNING_ALERT_THRESHOLD}회 이상: 관리자 확인이 필요해요." if count >= WARNING_ALERT_THRESHOLD else ""
                reply_parts.append(f"{name or target_id} · 경고 {count}회{alert}")
    return CommandResult(claim=claim)


async def _command_membership(context: CommandContext) -> CommandResult:
    api = context.api
    source = context.source
    source_type = context.source_type
    raw_chat_id = context.raw_chat_id
    stripped = context.stripped
    targets = context.targets
    reply_parts = context.reply_parts
    claim = context.claim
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
            lines = [f"{name or target_id} · 입퇴장",
                     f"첫 입장: {format_datetime(first_join)}",
                     f"마지막 퇴장: {format_datetime(last_left)}"]
        else:
            lines = ["본방 입퇴장" if not argument else "전체 방 입퇴장"]
        if not rows:
            lines.append("기록 없음 · 봇 수신 이후 기록만 조회 가능")
        else:
            rooms = {}
            for row in rows:
                rooms.setdefault(row["chat_id"], []).append(row)
            for room_rows in rooms.values():
                room_id = room_rows[0]["chat_id"] or ""
                room_label = next((r["chat_name"] for r in room_rows if r["chat_name"]), None) or f"대화방 ({room_id[-6:]})"
                room_label = await group_name_for(room_id, api, force=True, fallback=room_label)
                lines.extend(["", f"{room_label} · {len(room_rows)}건"])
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
                        time_label = event_local.strftime("%Y.%m.%d %H:%M")
                    except (ValueError, TypeError):
                        time_label = format_datetime(row["occurred_at"])
                    lines.append(f"{label} · {member_name or '이름 미확인'} · {time_label}")
        if argument or scope_chat_id:
            reply_parts.append("\n".join(lines)[:MAX_REPLY_CHARS])
    return CommandResult(claim=claim)


async def _command_db(context: CommandContext) -> CommandResult:
    reply_parts = context.reply_parts
    claim = context.claim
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
            "데이터베이스 내보내기에 실패했어요."
        )
    return CommandResult(claim=claim)


COMMAND_HANDLERS = {
    'personal': _command_personal,
    'nickname_generate': _command_nickname_generate,
    'cooldown_settings': _command_cooldown_settings,
    'search_select': _command_search_select,
    'settings_overview': _command_settings_overview,
    'user_search': _command_user_search,
    'reports': _command_reports,
    'main_room_settings': _command_main_room_settings,
    'help': _command_help,
    'stats user': _command_stats_user,
    'stats_summary': _command_stats_summary,
    'stats all': _command_stats_all,
    'stats me': _command_stats_me,
    'mentions': _command_mentions,
    'welcome_settings': _command_welcome_settings,
    'role_settings': _command_role_settings,
    'permission_settings': _command_permission_settings,
    'keyword_settings': _command_keyword_settings,
    'activity_settings': _command_activity_settings,
    'low_activity': _command_low_activity,
    'warning_alerts': _command_warning_alerts,
    'warnings': _command_warnings,
    'membership': _command_membership,
    'db': _command_db,
}

