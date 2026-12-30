"""Inspect or migrate one bounded batch of retained records after schema 19."""
import argparse
import asyncio
import hashlib
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
load_dotenv()
from linebot_app import database, object_store
from linebot_app.chat_thumbnails import make_thumbnail
from linebot_app.line_utils import is_countable_message


async def classify(limit):
    async with database.db_connect() as db, db.conn.transaction():
        rows = await db.conn.fetch("""SELECT id,message_text FROM messages
            WHERE message_type='text' AND report_countable IS NULL
            ORDER BY id DESC LIMIT $1 FOR UPDATE SKIP LOCKED""", limit)
        if not rows:
            return 0
        await db.conn.execute("""UPDATE messages m SET report_countable=b.flag
            FROM unnest($1::bigint[], $2::boolean[]) AS b(mid,flag) WHERE m.id=b.mid""",
            [r['id'] for r in rows], [is_countable_message('text',r['message_text']) for r in rows])
        return len(rows)


async def migrate(limit):
    if not object_store.writes_enabled() or not object_store.store():
        raise RuntimeError("MEDIA_STORAGE=r2 및 비공개 버킷 설정이 필요합니다.")
    async with database.db_connect() as db:
        assets = await db.conn.fetch("""SELECT a.hash,mm.content_type FROM media_assets a
            JOIN LATERAL (SELECT content_type FROM message_media WHERE asset_hash=a.hash
                AND status='ready' LIMIT 1) mm ON true
            WHERE a.data IS NOT NULL ORDER BY a.size_bytes DESC, a.hash LIMIT $1""",limit)
    changed = 0
    for digest,mime in assets:
        async with database.db_connect() as db:
            data = await db.conn.fetchval('SELECT data FROM media_assets WHERE hash=$1',digest)
        if data is None:
            continue
        if hashlib.sha256(data).hexdigest()!=digest:
            raise ValueError("DB 원본 해시 불일치")
        key = await object_store.upload(data,mime)
        remote = await asyncio.to_thread(object_store.store().read,key)
        if remote != data:
            raise ValueError("업로드 검증 실패. DB 원본을 유지합니다.")
        thumb = await asyncio.to_thread(make_thumbnail,data) if mime.startswith('image/') else None
        async with database.db_connect() as db:
            status = await db.conn.execute("""UPDATE media_assets SET data=NULL, object_key=$2,
                thumbnail=coalesce(thumbnail,$3) WHERE hash=$1 AND data IS NOT NULL
                AND encode(sha256(data),'hex')=$1""",digest,key,thumb)
        changed += int(status=='UPDATE 1')
        del data, remote
    return changed


async def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('task',choices=('classify','r2'))
    parser.add_argument('--limit',type=int,default=10)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    if not 1<=args.limit<=(20 if args.task=='r2' else 2000):
        parser.error("classify 1–2000, r2 1–20")
    import asyncpg
    dsn,ssl=database.asyncpg_connection_args(database.settings.database_url)
    if not dsn:
        parser.error('DATABASE_URL is required')
    database.db_pool=await asyncpg.create_pool(dsn,ssl=ssl,min_size=0,max_size=2,command_timeout=120)
    try:
        if not args.apply:
            async with database.db_connect() as db:
                sql = ("SELECT count(*) FROM messages WHERE message_type='text' AND report_countable IS NULL"
                       if args.task=='classify' else "SELECT count(*) FROM media_assets WHERE data IS NOT NULL")
                print("대상 수",await db.conn.fetchval(sql),"· 변경 없음")
            return
        print("처리 수",await (migrate if args.task=='r2' else classify)(args.limit))
    finally:
        await database.close_pool()


if __name__=='__main__':
    asyncio.run(main())
