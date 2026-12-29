"""Persist incoming LINE images independently of webhook response latency."""
import asyncio
import logging
import secrets

from .database import db_connect

log = logging.getLogger(__name__)
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_VIDEO_BYTES = 50 * 1024 * 1024
MAX_ATTEMPTS = 5


def video_content_type(data: bytes) -> str | None:
    # LINE video content is MP4. Reject other formats and oversized files.
    if 12 <= len(data) <= MAX_VIDEO_BYTES and data[4:8] == b"ftyp":
        return "video/mp4"
    return None


def image_content_type(data: bytes) -> str | None:
    if not data or len(data) > MAX_IMAGE_BYTES:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return None


async def claim_image():
    token = secrets.token_hex(16)
    async with db_connect() as db:
        # An interrupted final attempt must not remain in processing forever.
        await db.conn.execute("""UPDATE message_media SET status='failed',claim_token=NULL,lease_until=NULL
            WHERE status='processing' AND lease_until<=now() AND attempts>=$1""", MAX_ATTEMPTS)
        row = await db.conn.fetchrow("""WITH candidate AS (
            SELECT message_id FROM message_media
            WHERE attempts<$1 AND ((status='pending' AND next_attempt<=now())
                OR (status='processing' AND lease_until<=now()))
            ORDER BY next_attempt,message_id FOR UPDATE SKIP LOCKED LIMIT 1
        ) UPDATE message_media mm SET status='processing',attempts=mm.attempts+1,
            claim_token=$2,lease_until=now()+interval '120 seconds'
          FROM candidate c, messages m
          WHERE mm.message_id=c.message_id AND m.id=mm.message_id
          RETURNING mm.message_id,mm.attempts,m.line_message_id,m.message_type""", MAX_ATTEMPTS, token)
    return (row, token) if row else None


async def process_image(blob_api, row, token):
    data = None
    mime = None
    permanent = False
    try:
        data = bytes(await asyncio.wait_for(blob_api.get_message_content(row["line_message_id"]), 90 if row.get("message_type") == "video" else 20))
        mime = video_content_type(data) if row.get("message_type") == "video" else image_content_type(data)
        permanent = mime is None and bool(data)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        status = getattr(exc, "status", None)
        permanent = status in (400, 403, 404, 410)
        log.warning("채팅 미디어 다운로드 실패 (HTTP 상태: %s)", status)
    async with db_connect() as db:
        if mime:
            await db.conn.execute("""UPDATE message_media SET status='ready',content_type=$3,data=$4,
                claim_token=NULL,lease_until=NULL WHERE message_id=$1 AND claim_token=$2""",
                row["message_id"], token, mime, data)
        else:
            failed = permanent or row["attempts"] >= MAX_ATTEMPTS
            delay = min(300, 5 * 2 ** (row["attempts"] - 1))
            await db.conn.execute("""UPDATE message_media SET status=$3,claim_token=NULL,lease_until=NULL,
                next_attempt=now()+$4 * interval '1 second' WHERE message_id=$1 AND claim_token=$2""",
                row["message_id"], token, "failed" if failed else "pending", float(delay))


async def image_storage_loop(blob_api):
    while True:
        try:
            claim = await claim_image()
            if claim:
                await process_image(blob_api, *claim)
                continue
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("채팅 이미지 저장 작업 실패")
        await asyncio.sleep(3)
