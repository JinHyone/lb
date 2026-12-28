"""Global keyword replies with room-scoped setup sessions."""
from datetime import datetime, timezone, timedelta
import logging
import secrets
from .database import db_connect
from .line_utils import field, iso_now

log = logging.getLogger("linebot")
SESSION_TTL = timedelta(minutes=15)
MAX_IMAGE_BYTES = 10 * 1024 * 1024
GLOBAL_KEYWORD_CHAT = "__global__"


async def reaction_items(db, keyword):
    """Prefer the global entry; otherwise use the latest legacy registration."""
    return await (await db.execute(
        """SELECT * FROM keyword_reaction_items WHERE keyword=? AND chat_id=(
             SELECT chat_id FROM keyword_reactions WHERE keyword=?
             ORDER BY (chat_id=?) DESC, updated_at DESC, chat_id LIMIT 1
           ) ORDER BY position LIMIT 5""", (keyword, keyword, GLOBAL_KEYWORD_CHAT)
    )).fetchall()


async def list_reactions(db):
    return await (await db.execute(
        """WITH chosen AS (
             SELECT DISTINCT ON (keyword) keyword,chat_id FROM keyword_reactions
             ORDER BY keyword,(chat_id=?) DESC,updated_at DESC,chat_id
           ) SELECT c.keyword,COUNT(i.id) AS item_count FROM chosen c
             LEFT JOIN keyword_reaction_items i ON i.chat_id=c.chat_id AND i.keyword=c.keyword
             GROUP BY c.keyword ORDER BY c.keyword""", (GLOBAL_KEYWORD_CHAT,)
    )).fetchall()


async def delete_reaction(db, keyword):
    """Remove every legacy copy too, so an old reply cannot reappear."""
    async with db.conn.transaction():
        await db.conn.execute("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", keyword)
        await db.execute("DELETE FROM keyword_reaction_items WHERE keyword=?", (keyword,))
        deleted = await db.execute("DELETE FROM keyword_reactions WHERE keyword=?", (keyword,))
        return deleted.rowcount


async def cancel_setup(chat_id, user_id):
    async with db_connect() as db:
        async with db.conn.transaction():
            await db.execute("DELETE FROM keyword_setup_sessions WHERE chat_id=? AND admin_user_id=?", (chat_id, user_id))
            await db.execute("DELETE FROM keyword_setup_items WHERE chat_id=? AND admin_user_id=?", (chat_id, user_id))


def image_type(data):
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return None


def session_alive(created_at):
    try:
        started = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) - started <= SESSION_TTL
    except (ValueError, TypeError):
        return False


async def consume_setup(request, message, chat_id, user_id, *, permitted):
    """Return a reply for a pending setup, or None when there is no session."""
    if not user_id:
        return None
    async with db_connect() as db:
        session = await (await db.execute(
            "SELECT * FROM keyword_setup_sessions WHERE chat_id=? AND admin_user_id=?", (chat_id, user_id)
        )).fetchone()
    if not session:
        return None
    if not permitted or not session_alive(session["created_at"]):
        await cancel_setup(chat_id, user_id)
        return "키워드 설정 권한이 없거나 설정 시간이 만료됐어요."
    kind = field(message, "type")
    item = dict(kind=kind, text=None, package=None, sticker=None, data=None, content_type=None)
    if kind == "text":
        item["text"] = field(message, "text")
        if not item["text"]:
            return "빈 메시지는 등록할 수 없어요."
    elif kind == "sticker":
        item["package"] = field(message, "package_id", "packageId")
        item["sticker"] = field(message, "sticker_id", "stickerId")
        if not item["package"] or not item["sticker"]:
            return "스티커 정보를 확인할 수 없어요."
    elif kind == "image":
        from .config import settings
        if not settings.public_base_url.startswith("https://"):
            return "사진 응답을 사용하려면 공개 HTTPS 주소를 먼저 설정해 주세요."
        try:
            data = bytes(await request.app.state.line_blob_api.get_message_content(field(message, "id")))
            content_type = image_type(data)
            if len(data) > MAX_IMAGE_BYTES or not content_type:
                return "10MB 이하의 JPEG·PNG 사진을 보내 주세요."
            item.update(data=data, content_type=content_type)
        except Exception:
            log.exception("키워드 설정 사진 수신 실패")
            return "사진을 불러오지 못했어요. 다시 보내 주세요."
    else:
        return "텍스트·사진·LINE 스티커를 보내 주세요."
    async with db_connect() as db:
        async with db.conn.transaction():
            locked = await db.conn.fetchrow(
                "SELECT * FROM keyword_setup_sessions WHERE chat_id=$1 AND admin_user_id=$2 FOR UPDATE",
                chat_id, user_id)
            if not locked or locked["created_at"] != session["created_at"] or not session_alive(locked["created_at"]):
                return "설정이 변경됐어요. /키워드 설정으로 다시 시작해 주세요."
            count = await db.conn.fetchval(
                "SELECT count(*) FROM keyword_setup_items WHERE chat_id=$1 AND admin_user_id=$2", chat_id, user_id)
            await db.conn.execute(
                """INSERT INTO keyword_setup_items(chat_id,admin_user_id,position,item_type,text_content,
                   sticker_package_id,sticker_id,image_data,content_type) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9)""",
                chat_id, user_id, count + 1, kind, item["text"], item["package"], item["sticker"],
                item["data"], item["content_type"])
            count += 1
            expected = locked["expected_count"]
            if count < expected:
                return f"반응 {count}/{expected}개 저장했어요. 다음 메시지를 보내 주세요."
            keyword = locked["keyword"]
            await db.conn.execute("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))", keyword)
            await db.conn.execute(
                """INSERT INTO keyword_reactions(chat_id,keyword,updated_at) VALUES($1,$2,$3)
                   ON CONFLICT(chat_id,keyword) DO UPDATE SET updated_at=excluded.updated_at""",
                GLOBAL_KEYWORD_CHAT, keyword, iso_now())
            await db.conn.execute("DELETE FROM keyword_reaction_items WHERE chat_id=$1 AND keyword=$2", GLOBAL_KEYWORD_CHAT, keyword)
            rows = await db.conn.fetch(
                "SELECT * FROM keyword_setup_items WHERE chat_id=$1 AND admin_user_id=$2 ORDER BY position",
                chat_id, user_id)
            for row in rows:
                await db.conn.execute(
                    """INSERT INTO keyword_reaction_items(media_key,chat_id,keyword,position,item_type,text_content,
                       sticker_package_id,sticker_id,image_data,content_type) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10)""",
                    secrets.token_urlsafe(32) if row["item_type"] == "image" else None,
                    GLOBAL_KEYWORD_CHAT, keyword, row["position"], row["item_type"], row["text_content"],
                    row["sticker_package_id"], row["sticker_id"], row["image_data"], row["content_type"])
            await db.conn.execute("DELETE FROM keyword_setup_items WHERE chat_id=$1 AND admin_user_id=$2", chat_id, user_id)
            await db.conn.execute("DELETE FROM keyword_setup_sessions WHERE chat_id=$1 AND admin_user_id=$2", chat_id, user_id)
    return f"키워드 '{keyword}'에 반응 {count}개를 등록했어요. 모든 방에 적용돼요."
