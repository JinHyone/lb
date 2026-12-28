"""Authenticated dashboard operations sharing the bot's configuration and services."""
import base64
import binascii
import json
import secrets
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field, ValidationError
from starlette.background import BackgroundTask

from .dashboard import authorize
from .database import db_connect
from . import reports
from .permissions import (ROLES, ASSIGNABLE_ROLES, command_catalog, fixed_command_catalog,
                          load_role_emojis, validate_role_emoji, set_access, list_access)
from .activity_config import read_activity, update_activity, classify
from .cooldowns import settings_for, set_duration
from .keyword_reactions import (GLOBAL_KEYWORD_CHAT, list_reactions, delete_reaction,
                                MAX_IMAGE_BYTES, image_type)
from .line_utils import iso_now
from .config import settings

router = APIRouter(prefix="/api/dashboard/ops")

async def audit(db, action, target):
    await db.execute("INSERT INTO dashboard_ops_audit(action,target) VALUES(?,?)", (action, target[:200]))

async def rooms(db):
    rows = await db.conn.fetch("""WITH seen AS (
        SELECT chat_id,MAX(created_at) AS seen_at,NULL::text AS name FROM messages
        WHERE chat_id LIKE 'group:%' OR chat_id LIKE 'room:%' GROUP BY chat_id
        UNION ALL SELECT chat_id,MAX(occurred_at),MAX(chat_name) FROM membership_events
        WHERE chat_id LIKE 'group:%' OR chat_id LIKE 'room:%' GROUP BY chat_id
      ) SELECT chat_id,MAX(seen_at) AS seen_at,MAX(name) AS name FROM seen
      GROUP BY chat_id ORDER BY MAX(seen_at) DESC""")
    cache = await db.conn.fetch("SELECT key,value FROM bot_metadata WHERE key LIKE 'group_name:%'")
    names = {}
    for entry in cache:
        try:
            value = json.loads(entry["value"])
            if isinstance(value, dict) and isinstance(value.get("name"), str):
                names[entry["key"][len("group_name:"):]] = value["name"]
        except (ValueError, TypeError):
            pass
    return [dict(id=r["chat_id"], name=names.get(r["chat_id"]) or r["name"] or r["chat_id"],
                 seen_at=r["seen_at"]) for r in rows]

async def check_room(db, room):
    if room not in {r["id"] for r in await rooms(db)} and room not in (
        await reports.meta(db, "main_stats_room"), await reports.meta(db, "admin_report_room")
    ):
        raise HTTPException(422, "기록된 대화방을 선택하세요.")

@router.get("/config")
async def config(request: Request):
    authorize(request)
    async with db_connect() as db:
        room_list = await rooms(db)
        main = await reports.meta(db, "main_stats_room")
        admin = await reports.meta(db, "admin_report_room")
        for room in (main, admin):
            if room and room not in {r["id"] for r in room_list}:
                room_list.append(dict(id=room, name=room, seen_at=None))
        welcomes = {}
        for r in room_list:
            raw = await reports.meta(db, "welcome:" + r["id"])
            try:
                welcomes[r["id"]] = json.loads(raw) if raw else {}
            except (ValueError, TypeError):
                welcomes[r["id"]] = {}
        return dict(rooms=room_list, main=main, admin=admin,
                    weekly=(await reports.meta(db, "weekly_enabled")) == "true",
                    welcomes=welcomes, activity=await read_activity(db),
                    roles=await load_role_emojis(db), assignable_roles=ASSIGNABLE_ROLES,
                    commands=command_catalog(), fixed=fixed_command_catalog(),
                    cooldowns=await settings_for(db), image_upload=settings.public_base_url.startswith("https://"))

class RoomChange(BaseModel):
    kind: Literal["main", "admin", "weekly"]
    value: str | bool | None

@router.post("/rooms")
async def change_room(request: Request, body: RoomChange):
    authorize(request)
    async with db_connect() as db:
        if body.kind == "weekly":
            if type(body.value) is not bool:
                raise HTTPException(422, "켜짐 여부를 선택하세요.")
        elif body.value is not None:
            if not isinstance(body.value, str):
                raise HTTPException(422, "대화방을 선택하세요.")
            await check_room(db, body.value)
    if body.kind == "main":
        from .services import set_main_stats_room
        await set_main_stats_room(body.value)
        async with db_connect() as db:
            await audit(db, "본방 설정", body.value or "해제")
    else:
        async with db_connect() as db:
            async with db.conn.transaction():
                key = "admin_report_room" if body.kind == "admin" else "weekly_enabled"
                if body.value is None:
                    await db.execute("DELETE FROM bot_metadata WHERE key=?", (key,))
                else:
                    await reports.put(db, key, str(body.value).lower() if body.kind == "weekly" else body.value)
                await audit(db, "관리자방 설정" if body.kind == "admin" else "주간 보고 설정", str(body.value))
    return {"ok": True}

class Welcome(BaseModel):
    room: str = Field(max_length=200)
    enabled: bool
    message: str = Field(max_length=4500)

@router.post("/welcome")
async def welcome(request: Request, body: Welcome):
    authorize(request)
    if body.enabled and not body.message.strip():
        raise HTTPException(422, "환영 문구를 입력하세요.")
    async with db_connect() as db:
        await check_room(db, body.room)
        async with db.conn.transaction():
            await reports.put(db, "welcome:" + body.room, json.dumps(
                dict(enabled=body.enabled, message=body.message), ensure_ascii=False))
            await audit(db, "환영 설정", body.room)
    return {"ok": True}

class ActivityChange(BaseModel):
    male_min: int = Field(ge=1, le=100000)
    female_min: int = Field(ge=1, le=100000)
    male_emojis: list[str] = Field(max_length=20)
    female_emojis: list[str] = Field(max_length=20)

@router.post("/activity")
async def activity(request: Request, body: ActivityChange):
    authorize(request)
    async with db_connect() as db:
        try:
            values = await update_activity(db, body.model_dump())
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        await audit(db, "소통 설정", "기준 및 이모티콘")
    return values

class RoleChange(BaseModel):
    role: str = Field(max_length=20)
    emoji: str = Field(max_length=16)

@router.post("/role")
async def role(request: Request, body: RoleChange):
    authorize(request)
    if body.role not in ROLES:
        raise HTTPException(422, "직급을 확인하세요.")
    async with db_connect() as db:
        async with db.conn.transaction():
            await db.conn.execute("SELECT pg_advisory_xact_lock(724905)")
            try:
                validate_role_emoji(body.role, body.emoji, await load_role_emojis(db), admin=True)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            await reports.put(db, "role_emoji_" + body.role, body.emoji)
            await audit(db, "역할 설정", body.role)
    return {"ok": True}

class AccessChange(BaseModel):
    scope: Literal["role", "user"]
    subject: str = Field(min_length=1, max_length=128)
    command: str = Field(max_length=100)
    enabled: bool | None

@router.get("/access")
async def access(request: Request, scope: Literal["role", "user"], subject: str):
    authorize(request)
    if scope == "role" and subject not in ASSIGNABLE_ROLES:
        raise HTTPException(422, "직급을 확인하세요.")
    return {r["command"]: r["enabled"] for r in await list_access(scope, subject)}

@router.post("/access")
async def change_access(request: Request, body: AccessChange):
    authorize(request)
    try:
        await set_access(body.scope, body.subject, body.command, body.enabled)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    async with db_connect() as db:
        await audit(db, "권한 설정", body.scope + ":" + body.subject + " / " + body.command)
    return {"ok": True}

class CooldownChange(BaseModel):
    command: str = Field(max_length=100)
    minutes: int = Field(ge=0, le=10080)

@router.post("/cooldown")
async def cooldown(request: Request, body: CooldownChange):
    authorize(request)
    async with db_connect() as db:
        try:
            await set_duration(db, body.command, body.minutes * 60)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        await audit(db, "쿨타임 설정", body.command)
    return {"ok": True}

class Nickname(BaseModel):
    arguments: str = Field(max_length=100)

@router.post("/nickname")
async def nickname(request: Request, body: Nickname):
    authorize(request)
    from .nickname_generator import generate_nickname
    async with db_connect() as db:
        emojis = await load_role_emojis(db)
    try:
        return {"nickname": generate_nickname(body.arguments, emojis)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc

class ReplyItem(BaseModel):
    type: Literal["text", "sticker", "image"]
    text: str = Field(default="", max_length=4500)
    package: str = Field(default="", max_length=30)
    sticker: str = Field(default="", max_length=30)
    image: str = Field(default="", max_length=13981016)
    media_key: str = Field(default="", max_length=100)

class ReplyChange(BaseModel):
    keyword: str = Field(min_length=1, max_length=100)
    items: list[ReplyItem] = Field(min_length=1, max_length=5)

def keyword_check(value):
    value = value.strip()
    if not value or value.startswith("/") or len(value) > 100:
        raise HTTPException(422, "키워드는 /로 시작할 수 없으며 1~100자여야 합니다.")
    return value

@router.get("/replies")
async def replies(request: Request):
    authorize(request)
    async with db_connect() as db:
        rows = await db.conn.fetch("""WITH chosen AS (
            SELECT DISTINCT ON (keyword) keyword,chat_id FROM keyword_reactions
            ORDER BY keyword,(chat_id=$1) DESC,updated_at DESC,chat_id
          ) SELECT c.keyword,i.item_type,i.text_content,i.sticker_package_id,i.sticker_id,i.media_key
          FROM chosen c LEFT JOIN keyword_reaction_items i ON i.keyword=c.keyword AND i.chat_id=c.chat_id
          ORDER BY c.keyword,i.position""", GLOBAL_KEYWORD_CHAT)
    result = {}
    for r in rows:
        items = result.setdefault(r["keyword"], [])
        if r["item_type"]:
            items.append(dict(type=r["item_type"], text=r["text_content"] or "",
                              package=r["sticker_package_id"] or "", sticker=r["sticker_id"] or "",
                              media_key=r["media_key"]))
    return [{"keyword": k, "items": v} for k, v in result.items()]

@router.get("/reply-image/{key}")
async def reply_image(request: Request, key: str):
    authorize(request)
    async with db_connect() as db:
        row = await db.conn.fetchrow("SELECT image_data,content_type FROM keyword_reaction_items WHERE media_key=$1 AND item_type='image'", key)
    if not row or not row["image_data"]:
        raise HTTPException(404, "이미지가 없습니다.")
    return Response(bytes(row["image_data"]), media_type=row["content_type"], headers={"Cache-Control": "no-store"})

@router.post("/replies")
async def save_reply(request: Request):
    authorize(request)
    limit = 70 * 1024 * 1024
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > limit:
        raise HTTPException(413, "응답 파일 크기가 너무 큽니다.")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > limit:
            raise HTTPException(413, "응답 파일 크기가 너무 큽니다.")
        raw.extend(chunk)
    try:
        body = ReplyChange.model_validate_json(raw)
    except ValidationError as exc:
        raise HTTPException(422, "응답 형식을 확인하세요.") from exc
    keyword = keyword_check(body.keyword)
    items = []
    for item in body.items:
        data = content_type = None
        if item.type == "text" and not item.text.strip():
            raise HTTPException(422, "응답 문구를 입력하세요.")
        if item.type == "sticker" and not all(x.isascii() and x.isdigit() for x in (item.package, item.sticker)):
            raise HTTPException(422, "스티커 패키지 ID와 스티커 ID를 입력하세요.")
        if item.type == "image":
            if not settings.public_base_url.startswith("https://"):
                raise HTTPException(422, "이미지 응답에는 공개 HTTPS 주소가 필요합니다.")
            if item.image:
                try:
                    data = base64.b64decode(item.image, validate=True)
                    content_type = image_type(data)
                except (ValueError, binascii.Error):
                    pass
                if not data or len(data) > MAX_IMAGE_BYTES or not content_type:
                    raise HTTPException(422, "10MB 이하의 JPEG·PNG 이미지를 선택하세요.")
            elif not item.media_key:
                raise HTTPException(422, "이미지를 선택하세요.")
        items.append((item, data, content_type))
    async with db_connect() as db:
        async with db.conn.transaction():
            await db.conn.execute("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", keyword)
            await db.conn.execute("""INSERT INTO keyword_reactions(chat_id,keyword,updated_at) VALUES($1,$2,$3)
                ON CONFLICT(chat_id,keyword) DO UPDATE SET updated_at=excluded.updated_at""",
                GLOBAL_KEYWORD_CHAT, keyword, iso_now())
            resolved = []
            for item, data, content_type in items:
                if item.type == "image" and data is None:
                    old = await db.conn.fetchrow("""SELECT image_data,content_type FROM keyword_reaction_items
                        WHERE media_key=$1 AND keyword=$2 AND item_type='image'""", item.media_key, keyword)
                    if not old or not old["image_data"]:
                        raise HTTPException(422, "기존 이미지를 찾을 수 없습니다.")
                    data, content_type = bytes(old["image_data"]), old["content_type"]
                resolved.append((item, data, content_type))
            await db.conn.execute("DELETE FROM keyword_reaction_items WHERE chat_id=$1 AND keyword=$2", GLOBAL_KEYWORD_CHAT, keyword)
            for pos, (item, data, content_type) in enumerate(resolved, 1):
                await db.conn.execute("""INSERT INTO keyword_reaction_items(media_key,chat_id,keyword,position,item_type,
                    text_content,sticker_package_id,sticker_id,image_data,content_type) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)""",
                    secrets.token_urlsafe(32) if data else None, GLOBAL_KEYWORD_CHAT, keyword, pos, item.type,
                    item.text if item.type == "text" else None, item.package if item.type == "sticker" else None,
                    item.sticker if item.type == "sticker" else None, data, content_type)
            await audit(db, "키워드 응답 저장", keyword)
    return {"ok": True}

class ReplyDelete(BaseModel):
    keyword: str = Field(max_length=100)

@router.post("/replies/delete")
async def remove_reply(request: Request, body: ReplyDelete):
    authorize(request)
    keyword = keyword_check(body.keyword)
    async with db_connect() as db:
        async with db.conn.transaction():
            count = await delete_reaction(db, keyword)
            await audit(db, "키워드 응답 삭제", keyword)
    return {"deleted": count}

@router.get("/audit")
async def ops_audit(request: Request):
    authorize(request)
    async with db_connect() as db:
        rows = await db.conn.fetch("SELECT action,target,created_at FROM dashboard_ops_audit ORDER BY id DESC LIMIT 100")
    return [dict(r) for r in rows]

@router.get("/report")
async def report(request: Request, kind: Literal["weekly", "activity", "low", "warnings", "alerts", "membership", "stats", "mentions"],
                 period: Literal["current", "last", "month"] = "current", days: int = 7, offset: int = 0,
                 room: str | None = None):
    authorize(request)
    if not 1 <= days <= 90 or not 0 <= offset <= 365:
        raise HTTPException(422, "조회 기간을 확인하세요.")
    async with db_connect() as db:
        main = await reports.meta(db, "main_stats_room")
        if kind == "mentions":
            if room:
                await check_room(db, room)
            rows = await db.conn.fetch("""SELECT m.chat_id,m.sender_id,m.target_id,m.original_text,m.created_at,m.status,
                s.display_name AS sender_name,t.display_name AS target_name FROM mentions m
                LEFT JOIN users s ON s.user_id=m.sender_id LEFT JOIN users t ON t.user_id=m.target_id
                WHERE ($1::text IS NULL OR m.chat_id=$1) ORDER BY m.id DESC LIMIT 100""", room)
            return jsonable_encoder({"kind": kind, "rows": [dict(r) for r in rows]})
        if kind == "membership":
            if room:
                await check_room(db, room)
            rows = await db.conn.fetch("""SELECT e.chat_id,e.chat_name,e.user_id,u.display_name,e.event_type,e.occurred_at
                FROM membership_events e LEFT JOIN users u USING(user_id)
                WHERE ($1::text IS NULL OR e.chat_id=$1) ORDER BY e.occurred_at DESC,e.id DESC LIMIT 100""", room)
            return jsonable_encoder({"kind": kind, "rows": [dict(r) for r in rows]})
        if not main:
            raise HTTPException(422, "본방을 먼저 설정하세요.")
        name = next((r["name"] for r in await rooms(db) if r["id"] == main), "본방")
        if kind in ("warnings", "alerts"):
            from .config import settings
            rows = await db.conn.fetch("""SELECT w.target_id,u.display_name,COUNT(*) AS count
                FROM moderation_warnings w LEFT JOIN users u ON u.user_id=w.target_id
                WHERE w.chat_id=$1 AND w.active GROUP BY w.target_id,u.display_name
                HAVING COUNT(*) >= $2 ORDER BY count DESC LIMIT 100""", main,
                settings.warning_alert_threshold if kind == "alerts" else 1)
            return jsonable_encoder({"kind": kind, "rows": [dict(r) for r in rows]})
        if kind == "low":
            activity_config = await read_activity(db)
    if kind == "activity":
        return jsonable_encoder({"kind": kind, "payload": await reports.activity(main, name, days)})
    from .services import current_member_ids, low_activity_users
    if kind in ("weekly", "stats"):
        from .services import verified_members, statistics
        members = await verified_members(request.app.state.line_api, main)
        if kind == "weekly":
            return jsonable_encoder({"kind": kind, "payload": await reports.weekly(main, name, period, members)})
        stats = await statistics(day_offset=offset, member_ids=members)
        top = stats["top"][:50]
        async with db_connect() as db:
            names = {r["user_id"]: r["display_name"] for r in await db.conn.fetch(
                "SELECT user_id,display_name FROM users WHERE user_id=ANY($1::text[])", [r["user_id"] for r in top])}
        return jsonable_encoder({"kind": kind, "date": stats["date"], "total": stats["total"],
            "day_count": stats["day_count"], "users": stats["users"],
            "rows": [dict(name=names.get(r["user_id"]), count=r["count"], user_id=r["user_id"]) for r in top]})
    members = await current_member_ids(main, request.app.state.line_api)
    from .message_handler import verified_member_name
    import asyncio
    selected, rows = await low_activity_users(main, offset, members)
    async with db_connect() as db:
        names = {r["user_id"]: r["display_name"] for r in await db.conn.fetch(
            "SELECT user_id,display_name FROM users WHERE user_id=ANY($1::text[])", [r["user_id"] for r in rows])}
    # When listing is unavailable, verify individual candidates with LINE.
    semaphore = asyncio.Semaphore(5)
    async def examine(row):
        uid = row["user_id"]
        label = names.get(uid)
        if members is None:
            async with semaphore:
                label = await verified_member_name(*[main.partition(":")[0], main.partition(":")[2], uid, request.app.state.line_api])
        group = classify(label, activity_config)
        if group and row["day_count"] < group[1]:
            return dict(user_id=uid, name=label, group=group[0], threshold=group[1], count=row["day_count"])
    try:
        results = await asyncio.gather(*(examine(r) for r in rows))
    except Exception as exc:
        raise HTTPException(503, "LINE 참여자 확인에 실패했습니다.") from exc
    return jsonable_encoder({"kind": kind, "date": selected, "rows": [r for r in results if r]})

@router.post("/export")
async def export(request: Request):
    authorize(request)
    import tempfile
    from .exporters import stream_database_export
    import os
    fd, path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    try:
        await stream_database_export(Path(path))
        async with db_connect() as db:
            await audit(db, "DB 내보내기", "JSON")
        return FileResponse(path, media_type="application/octet-stream", filename="database.json",
                            background=BackgroundTask(Path(path).unlink, missing_ok=True))
    except BaseException:
        Path(path).unlink(missing_ok=True)
        raise


@router.get("/access-state")
async def access_state(request: Request, user_id: str):
    authorize(request)
    if not user_id or len(user_id) > 128:
        raise HTTPException(422, "사용자를 확인하세요.")
    from .permissions import identity_for, parse_role_permissions, command_statuses
    async with db_connect() as db:
        user = await db.conn.fetchrow(
            "SELECT user_id,display_name,display_name_updated_at,last_seen FROM users WHERE user_id=$1", user_id)
        if not user:
            raise HTTPException(404, "사용자를 찾을 수 없습니다.")
        emojis = await load_role_emojis(db)
        legacy = parse_role_permissions(await reports.meta(db, "role_permissions"))
        identity = identity_for(user_id, user["display_name"], emojis, legacy, settings.admin_user_ids)
        rows = await db.conn.fetch("""SELECT scope,subject,command,enabled FROM command_access_rules
            WHERE (scope='role' AND subject=ANY($1::text[])) OR (scope='user' AND subject=$2)""",
            identity["roles"], user_id)
        main = await reports.meta(db, "main_stats_room")
        membership = warning_count = None
        if main:
            membership = await db.conn.fetchrow("""SELECT event_type,occurred_at FROM membership_events
                WHERE chat_id=$1 AND user_id=$2 ORDER BY occurred_at DESC,id DESC LIMIT 1""", main, user_id)
            warning_count = await db.conn.fetchval("""SELECT COUNT(*) FROM moderation_warnings
                WHERE chat_id=$1 AND target_id=$2 AND active=TRUE""", main, user_id)
        return jsonable_encoder({
            "membership": dict(membership) if membership else None, "main_configured": bool(main),
            "warning_count": warning_count,
            "user": dict(user), "roles": identity["roles"], "admin": identity["admin"],
            "permission_manager": identity["permission_manager"],
            "commands": command_statuses(identity, rows, user_id)
        })


@router.post("/access-state/refresh")
async def refresh_access_state(request: Request, user_id: str):
    authorize(request)
    if not user_id or len(user_id) > 128:
        raise HTTPException(422, "사용자를 확인하세요.")
    from .line_client import retry_read
    from .line_utils import field
    async with db_connect() as db:
        if not await db.conn.fetchval("SELECT 1 FROM users WHERE user_id=$1", user_id):
            raise HTTPException(404, "사용자를 찾을 수 없습니다.")
        room = await db.conn.fetchval("""SELECT chat_id FROM (
            SELECT chat_id,created_at AS at FROM messages WHERE user_id=$1
            UNION ALL SELECT chat_id,occurred_at FROM membership_events WHERE user_id=$1
            ) r WHERE chat_id LIKE 'group:%' OR chat_id LIKE 'room:%'
            ORDER BY at DESC LIMIT 1""", user_id)
    api = request.app.state.line_api
    try:
        if room:
            kind, _, raw = room.partition(":")
            method = api.get_group_member_profile if kind == "group" else api.get_room_member_profile
            profile = await retry_read(lambda: method(raw, user_id))
        else:
            profile = await retry_read(lambda: api.get_profile(user_id))
        name = field(profile, "display_name", "displayName")
        if not name:
            raise ValueError("프로필 이름 없음")
    except Exception as exc:
        raise HTTPException(503, "LINE 프로필을 확인하지 못했습니다. 저장된 상태를 유지합니다.") from exc
    async with db_connect() as db:
        await reports.save_name(db, user_id, name)
    return {"ok": True}
