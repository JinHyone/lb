"""Deduplicate one bounded batch of legacy media. Dry run unless --apply is given."""
import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv()
import asyncpg
from linebot_app.config import settings
from linebot_app.database import asyncpg_connection_args


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write one batch to the database")
    parser.add_argument("--limit", type=int, default=10, help="Rows per batch (1–100)")
    args = parser.parse_args()
    if not 1 <= args.limit <= 100:
        parser.error("--limit must be between 1 and 100")
    if not settings.database_url:
        parser.error("DATABASE_URL is required")
    dsn, ssl = asyncpg_connection_args(settings.database_url)
    conn = await asyncpg.connect(dsn, ssl=ssl, command_timeout=120)
    try:
        if not args.apply:
            row = await conn.fetchrow("""SELECT count(*) AS rows,
                coalesce(sum(octet_length(data)),0) AS bytes FROM message_media
                WHERE status='ready' AND data IS NOT NULL AND asset_hash IS NULL""")
            print(f"Legacy rows: {row['rows']}, bytes: {row['bytes']}. No changes made.")
            return
        async with conn.transaction():
            result = await conn.fetchval("""WITH batch AS MATERIALIZED (
                SELECT message_id,data FROM message_media
                WHERE status='ready' AND data IS NOT NULL AND asset_hash IS NULL
                ORDER BY message_id LIMIT $1 FOR UPDATE SKIP LOCKED
            ), hashed AS MATERIALIZED (
                SELECT message_id,data,encode(sha256(data),'hex') AS hash FROM batch
            ), inserted AS (
                INSERT INTO media_assets(hash,data,size_bytes)
                SELECT DISTINCT ON (hash) hash,data,octet_length(data)
                FROM hashed ORDER BY hash
                ON CONFLICT(hash) DO NOTHING
            ), updated AS (
                UPDATE message_media mm SET asset_hash=h.hash,data=NULL
                FROM hashed h WHERE mm.message_id=h.message_id
                RETURNING mm.message_id
            ) SELECT count(*) FROM updated""", args.limit)
        print(f"Deduplicated {result} rows in one batch.")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(main())
