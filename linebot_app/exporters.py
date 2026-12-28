"""DB JSON 내보내기 및 만료 토큰 관리."""
from __future__ import annotations

import json
import logging
import secrets
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import database
from .config import settings

log = logging.getLogger("linebot.exporters")
_export_tokens: dict[str, tuple[str, float]] = {}


def cleanup_expired_exports() -> None:
    now = time.time()
    for token, (file_path, expires_at) in list(_export_tokens.items()):
        if expires_at <= now:
            _export_tokens.pop(token, None)
            try:
                Path(file_path).unlink(missing_ok=True)
            except OSError:
                log.warning("만료된 내보내기 파일 삭제 실패: %s", file_path)
    if settings.export_dir.exists():
        for path in settings.export_dir.glob("database_*.json"):
            try:
                if now - path.stat().st_mtime > settings.export_ttl * 2:
                    path.unlink(missing_ok=True)
            except OSError:
                log.warning("오래된 내보내기 파일 정리 실패: %s", path)


async def export_database_to_json(output_path: Path) -> None:
    if database.db_pool is None:
        raise RuntimeError("데이터베이스 풀이 아직 초기화되지 않았습니다.")
    async with database.db_pool.acquire() as conn:
        table_rows = await conn.fetch("""
            SELECT tablename FROM pg_tables
            WHERE schemaname = 'public' AND tablename NOT LIKE 'pg_%'
            ORDER BY tablename
        """)
        result = {
            "exported_at": datetime.now(ZoneInfo(settings.timezone)).isoformat(),
            "database": "PostgreSQL",
            "tables": {},
        }
        for item in table_rows:
            table_name = item["tablename"]
            safe_name = table_name.replace('"', '""')
            rows = await conn.fetch(f'SELECT * FROM "{safe_name}"')
            result["tables"][table_name] = [dict(row) for row in rows]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2, default=str)


async def create_database_export() -> str:
    cleanup_expired_exports()
    if not settings.public_base_url:
        raise RuntimeError("PUBLIC_BASE_URL 환경변수가 설정되지 않았습니다.")
    token = secrets.token_urlsafe(32)
    file_path = settings.export_dir / f"database_{token}.json"
    try:
        await export_database_to_json(file_path)
        _export_tokens[token] = (str(file_path), time.time() + settings.export_ttl)
        return f"{settings.public_base_url}/exports/{token}"
    except Exception:
        file_path.unlink(missing_ok=True)
        raise


def resolve_export(token: str) -> Path | None:
    cleanup_expired_exports()
    item = _export_tokens.get(token)
    if not item:
        return None
    file_path, expires_at = item
    path = Path(file_path)
    if expires_at <= time.time() or not path.is_file():
        _export_tokens.pop(token, None)
        path.unlink(missing_ok=True)
        return None
    return path

async def stream_database_export(output_path: Path) -> None:
    """Write a consistent JSON snapshot in batches to limit server memory use."""
    import asyncio
    from fastapi import HTTPException
    if database.db_pool is None:
        raise RuntimeError("데이터베이스 연결이 준비되지 않았습니다.")
    async with database.db_pool.acquire() as conn:
        async with conn.transaction(isolation="repeatable_read"):
            locked = await conn.fetchval("SELECT pg_try_advisory_xact_lock(724908)")
            if not locked:
                raise HTTPException(409, "다른 내보내기가 진행 중입니다.")
            tables = await conn.fetch("""SELECT tablename FROM pg_tables
                WHERE schemaname='public' AND tablename NOT LIKE 'pg_%' ORDER BY tablename""")
            stamp = datetime.now(ZoneInfo(settings.timezone)).isoformat()
            with output_path.open("w", encoding="utf-8") as file:
                file.write('{"exported_at":' + json.dumps(stamp) + ',"database":"PostgreSQL","tables":{')
                for index, table in enumerate(tables):
                    name = table["tablename"]
                    quoted = name.replace('"', '""')
                    if index:
                        file.write(",")
                    file.write(json.dumps(name, ensure_ascii=False) + ":[")
                    batch = []
                    first = True
                    def write_batch(values, is_first):
                        text = ",".join(json.dumps(dict(row), ensure_ascii=False, default=str) for row in values)
                        file.write(("" if is_first else ",") + text)
                    async for row in conn.cursor(f'SELECT * FROM "{quoted}"', prefetch=10):
                        batch.append(row)
                        if len(batch) == 10:
                            await asyncio.to_thread(write_batch, batch, first)
                            first = False
                            batch = []
                    if batch:
                        await asyncio.to_thread(write_batch, batch, first)
                    file.write("]")
                file.write("}}")
