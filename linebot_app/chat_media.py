"""Persist LINE media promptly in a durable PostgreSQL queue."""
import asyncio
import logging
import secrets

from .database import db_connect

log = logging.getLogger(__name__)
MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_VIDEO_BYTES = 50 * 1024 * 1024
MAX_AUDIO_BYTES = 50 * 1024 * 1024
MAX_ATTEMPTS = 5
MEDIA_WORKERS = 4
QUEUE_POLL_SECONDS = 0.75
IMAGE_MIME_TYPES = frozenset({
    "image/jpeg", "image/png", "image/gif", "image/webp", "image/bmp",
    "image/tiff", "image/avif", "image/heic", "image/heif",
})
AUDIO_MIME_TYPES = frozenset({
    "audio/mp4", "audio/x-m4a", "audio/mpeg", "audio/wav",
    "audio/ogg", "audio/flac", "audio/aac",
})
MEDIA_MIME_TYPES = IMAGE_MIME_TYPES | AUDIO_MIME_TYPES | {"video/mp4"}
_wakeup = None


def notify_media_available():
    """Wake local workers after the enqueue transaction commits."""
    if _wakeup is not None:
        _wakeup.set()


def video_content_type(data: bytes) -> str | None:
    if data and 12 <= len(data) <= MAX_VIDEO_BYTES and data[4:8] == b"ftyp":
        return "video/mp4"
    return None


def audio_content_type(data: bytes) -> str | None:
    if not data or len(data) > MAX_AUDIO_BYTES:
        return None
    if len(data) >= 12 and data[4:8] == b"ftyp":
        # LINE commonly returns M4A in an ISO BMFF container.
        size = int.from_bytes(data[:4], "big")
        if 16 <= size <= min(len(data), 4096) and size % 4 == 0:
            brands = {bytes(data[8:12])} | {bytes(data[i:i+4]) for i in range(16, size, 4)}
            if brands & {b"avif", b"avis", b"heic", b"heix", b"mif1", b"msf1"}:
                return None
            return "audio/mp4"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    if data.startswith(b"OggS"):
        return "audio/ogg"
    if data.startswith(b"fLaC"):
        return "audio/flac"
    if data.startswith(b"ID3"):
        return "audio/mpeg"
    if len(data) >= 2 and data[0] == 0xff and data[1] & 0xe0 == 0xe0:
        return "audio/aac" if data[1] & 0xf6 == 0xf0 else "audio/mpeg"
    return None


def image_content_type(data: bytes) -> str | None:
    if not data or len(data) > MAX_IMAGE_BYTES:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if len(data) >= 14 and data.startswith(b"BM"):
        return "image/bmp"
    if data.startswith((b"II*\x00", b"MM\x00*")):
        return "image/tiff"
    # ISO BMFF major and compatible brands. Check the ftyp box bounds.
    if len(data) >= 16 and data[4:8] == b"ftyp":
        size = int.from_bytes(data[:4], "big")
        if 16 <= size <= min(len(data), 4096) and size % 4 == 0:
            brands = {bytes(data[8:12])} | {bytes(data[i:i+4]) for i in range(16, size, 4)}
            if brands & {b"avif", b"avis"}:
                return "image/avif"
            if brands & {b"heic", b"heix", b"hevc", b"hevx"}:
                return "image/heic"
            if brands & {b"mif1", b"msf1"}:
                return "image/heif"
    return None


async def claim_image():
    token = secrets.token_hex(16)
    async with db_connect() as db:
        await db.conn.execute("""UPDATE message_media SET status='failed',claim_token=NULL,lease_until=NULL
            WHERE status='processing' AND lease_until<=now() AND attempts>=$1""", MAX_ATTEMPTS)
        row = await db.conn.fetchrow("""WITH candidate AS (
            SELECT message_id FROM message_media
            WHERE attempts<$1 AND ((status='pending' AND next_attempt<=now())
                OR (status='processing' AND lease_until<=now()))
            ORDER BY message_id FOR UPDATE SKIP LOCKED LIMIT 1
        ) UPDATE message_media mm SET status='processing',attempts=mm.attempts+1,
            claim_token=$2,lease_until=now()+interval '120 seconds'
          FROM candidate c, messages m
          WHERE mm.message_id=c.message_id AND m.id=mm.message_id
          RETURNING mm.message_id,mm.attempts,m.line_message_id,m.message_type""", MAX_ATTEMPTS, token)
    return (row, token) if row else None


async def process_image(blob_api, row, token):
    mime = None
    permanent = False
    data = None
    try:
        kind = row.get("message_type")
        timed_media = kind in ("video", "audio")
        data = await asyncio.wait_for(blob_api.get_message_content(row["line_message_id"]), 90 if timed_media else 20)
        detect = audio_content_type if kind == "audio" else video_content_type if kind == "video" else image_content_type
        mime = detect(data)
        permanent = mime is None and bool(data)
        if timed_media and not data:
            # LINE may return 202 while preparing audio/video. Retry within the queue.
            try:
                status = await asyncio.wait_for(
                    blob_api.get_message_content_transcoding_by_message_id(row["line_message_id"]), 10)
                permanent = getattr(status, "status", None) == "failed"
            except asyncio.CancelledError:
                raise
            except Exception:
                log.debug("미디어 변환 상태 확인 실패 (메시지 ID: %s)", row["message_id"])
        if permanent:
            log.warning("미디어 형식 또는 용량 제한으로 저장 생략 (메시지 ID: %s, 바이트: %s)",
                        row["message_id"], len(data or b""))
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        status = getattr(exc, "status", None)
        permanent = status in (400, 403, 404, 410)
        log.warning("채팅 미디어 다운로드 실패 (메시지 ID: %s, HTTP 상태: %s, 오류: %s)",
                    row["message_id"], status, type(exc).__name__)
    async with db_connect() as db:
        if mime:
            await db.conn.execute("""UPDATE message_media SET status='ready',content_type=$3,data=$4,
                claim_token=NULL,lease_until=NULL WHERE message_id=$1 AND claim_token=$2""",
                row["message_id"], token, mime, bytes(data))
        else:
            failed = permanent or row["attempts"] >= MAX_ATTEMPTS
            delay = min(60, (5 if row.get("message_type") in ("audio", "video") else 1) * 2 ** (row["attempts"] - 1))
            await db.conn.execute("""UPDATE message_media SET status=$3,claim_token=NULL,lease_until=NULL,
                next_attempt=now()+$4 * interval '1 second' WHERE message_id=$1 AND claim_token=$2""",
                row["message_id"], token, "failed" if failed else "pending", float(delay))


async def _media_worker(blob_api, wakeup):
    while True:
        # Clear before claiming so an enqueue during the query is not lost.
        wakeup.clear()
        try:
            claim = await claim_image()
            if claim:
                await process_image(blob_api, *claim)
                continue
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("채팅 미디어 저장 작업 실패")
        try:
            await asyncio.wait_for(wakeup.wait(), QUEUE_POLL_SECONDS)
        except TimeoutError:
            pass


async def image_storage_loop(blob_api):
    global _wakeup
    wakeup = asyncio.Event()
    _wakeup = wakeup
    try:
        async with asyncio.TaskGroup() as group:
            for _ in range(MEDIA_WORKERS):
                group.create_task(_media_worker(blob_api, wakeup))
    finally:
        _wakeup = None
