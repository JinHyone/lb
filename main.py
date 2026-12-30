from __future__ import annotations
import asyncio
import logging
import re
import time
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware

load_dotenv()

from linebot_app import database, reports
from linebot_app.config import settings
from linebot_app.database import db_connect
from linebot_app.services import cleanup_old_data, statistics
from linebot_app.exporters import resolve_export
from linebot_app.line_client import create_line_clients, close_line_client
from linebot_app.scheduler import start_cleanup_task, stop_task
from linebot_app.message_handler import init_db

CHANNEL_SECRET = settings.line_channel_secret
CHANNEL_ACCESS_TOKEN = settings.line_channel_access_token
RETENTION_DAYS = settings.retention_days
logging.basicConfig(
    level=settings.log_level,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("linebot")

if not CHANNEL_SECRET or not CHANNEL_ACCESS_TOKEN:
    raise RuntimeError("LINE_CHANNEL_SECRET과 LINE_CHANNEL_ACCESS_TOKEN 환경변수를 설정해야 합니다.")

from linebot_app.webhook import router as webhook_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    from contextlib import AsyncExitStack
    from linebot_app.monitoring import ErrorAlerts, send_server_alert

    async with AsyncExitStack() as stack:
        stack.push_async_callback(database.close_pool)
        await init_db()
        client, app.state.line_api, app.state.line_blob_api = create_line_clients(CHANNEL_ACCESS_TOKEN)
        stack.push_async_callback(close_line_client, client)
        app.state.error_alerts = ErrorAlerts()
        stack.push_async_callback(app.state.error_alerts.close)
        app.state.notify_error = lambda: app.state.error_alerts.notify(lambda: send_server_alert(app.state.line_api))
        task = start_cleanup_task(app.state.notify_error)
        stack.push_async_callback(stop_task, task)
        weekly_task = asyncio.create_task(reports.weekly_loop(app.state.line_api))
        stack.push_async_callback(stop_task, weekly_task)
        from linebot_app.keyword_index import index_loop
        stack.push_async_callback(stop_task, asyncio.create_task(index_loop()))
        from linebot_app.account_status import account_check_loop
        stack.push_async_callback(stop_task, asyncio.create_task(account_check_loop(app.state.line_api)))
        from linebot_app.chat_media import image_storage_loop
        stack.push_async_callback(stop_task, asyncio.create_task(image_storage_loop(app.state.line_blob_api)))
        yield



app = FastAPI(title="LINE 커뮤니티 봇", version="2.1.0", lifespan=lifespan)


class DashboardCompression:
    """Compress textual responses only, without buffering large media."""
    def __init__(self, app):
        self.app = app
        self.compressed = GZipMiddleware(app, minimum_size=1024, compresslevel=4)

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        binary = ("/api/dashboard/message-", "/api/dashboard/ops/reply-image/")
        compress = (path.startswith(("/api/dashboard/", "/dashboard-assets/assets/"))
                    and not path.startswith(binary))
        await (self.compressed if compress else self.app)(scope, receive, send)


app.add_middleware(DashboardCompression)


@app.middleware("http")
async def operational_metrics(request: Request, call_next):
    from linebot_app.monitoring import record_request
    start = time.monotonic()
    status = 500
    error = None
    try:
        response = await call_next(request)
        status = response.status_code
        if request.url.path.startswith("/api/dashboard/"):
            response.headers["Cache-Control"] = "no-store"
        elif request.url.path.startswith("/dashboard-assets/assets/") and response.status_code in (200, 304):
            # Vite generates content-hashed filenames in this directory.
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response
    except Exception as exc:
        error = type(exc).__name__
        raise
    finally:
        from linebot_app.monitoring import observe
        observe(request.url.path,status,time.monotonic()-start,error)
        record_request(status, time.monotonic() - start)
        if status >= 500 and hasattr(request.app.state, "notify_error"):
            request.app.state.notify_error()


DASHBOARD_DIR = Path(__file__).resolve().parent / "linebot_app" / "web"
if (DASHBOARD_DIR / "dist").is_dir():
    app.mount("/dashboard-assets", StaticFiles(directory=DASHBOARD_DIR / "dist"), name="dashboard-assets")


@app.get("/", include_in_schema=False)
async def dashboard_home():
    """Serve the React dashboard; the data API remains token-protected."""
    dashboard_file = DASHBOARD_DIR / "dist" / "index.html"
    if not dashboard_file.is_file():
        raise HTTPException(status_code=503, detail="대시보드 빌드가 필요합니다.")
    return FileResponse(dashboard_file, media_type="text/html; charset=utf-8")


@app.get("/health", include_in_schema=False)
async def health():
    return {"status": "ok", "service": "line-community-bot"}


from linebot_app.dashboard import router as dashboard_router, authorize
app.include_router(dashboard_router)
from linebot_app.dashboard_ops import router as dashboard_ops_router
app.include_router(dashboard_ops_router)
from linebot_app.console import router as console_router
app.include_router(console_router)

@app.get("/api/dashboard/summary")
async def dashboard_summary(request: Request):
    """Return operational metrics only to a caller with the dashboard admin token."""
    authorize(request)

    current = await statistics(include_top=False)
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
        data, _ = await reports.buckets(db, room, start, end+timedelta(days=1))
    counts = reports.by_day(data)
    active = defaultdict(set)
    for uid,day,_ in data: active[day].add(uid)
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


app.include_router(webhook_router)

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
    from linebot_app.image_reports import report_bytes
    cached = report_bytes(token)
    if cached is not None:
        return Response(content=cached,media_type="image/png",headers={"Cache-Control":"private, no-store"})
    async with db_connect() as db:
        row=await (await db.execute("SELECT image_data FROM report_images WHERE token=? AND expires_at>?",(token,int(time.time())))).fetchone()
    if not row: raise HTTPException(404)
    return Response(content=bytes(row[0]),media_type="image/png",headers={"Cache-Control":"private, no-store"})
