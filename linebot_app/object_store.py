"""Opt-in private R2 storage. No implicit credentials or public endpoints."""
import asyncio
from functools import lru_cache
import logging
import os
import re
import secrets

from .database import db_connect

log = logging.getLogger(__name__)


class PrivateStore:
    def __init__(self, account, bucket, access, secret):
        from botocore.config import Config
        import boto3
        if not (re.fullmatch('[a-f0-9]{32}', account) and re.fullmatch('[a-z0-9][a-z0-9-]{1,61}[a-z0-9]', bucket)
                and access and secret):
            raise ValueError("R2 설정을 확인해 주세요.")
        self.bucket = bucket
        self.id = account + '/' + bucket
        self.client = boto3.client(
            's3', region_name='auto', endpoint_url=f'https://{account}.r2.cloudflarestorage.com',
            aws_access_key_id=access, aws_secret_access_key=secret,
            config=Config(signature_version='s3v4', connect_timeout=4, read_timeout=15,
                          retries={'total_max_attempts': 2}, s3={'addressing_style': 'path'},
                          request_checksum_calculation='when_required'))

    def put(self, key, payload, mime):
        self.client.put_object(Bucket=self.bucket, Key=key, Body=payload, ContentType=mime,
                               CacheControl='private, no-store')

    def url(self, key, *, download=False):
        params = {'Bucket': self.bucket, 'Key': key}
        if download:
            params['ResponseContentDisposition'] = 'attachment'
        return self.client.generate_presigned_url('get_object', Params=params, ExpiresIn=300)

    def read(self, key):
        response = self.client.get_object(Bucket=self.bucket, Key=key)
        try:
            return response['Body'].read()
        finally:
            response['Body'].close()

    def remove(self, key):
        self.client.delete_object(Bucket=self.bucket, Key=key)


@lru_cache(maxsize=1)
def store():
    if not os.getenv('R2_ACCOUNT_ID'):
        return None
    return PrivateStore(*(os.getenv(k, '').strip() for k in
                          ('R2_ACCOUNT_ID','R2_BUCKET','R2_ACCESS_KEY_ID','R2_SECRET_ACCESS_KEY')))


def writes_enabled():
    return os.getenv('MEDIA_STORAGE', 'postgres').lower() == 'r2'


async def upload(payload, mime):
    # Register before the PUT. A failed or competing upload remains eligible for cleanup.
    client = await asyncio.to_thread(store)
    if client is None:
        raise RuntimeError("R2 설정이 없습니다.")
    key = 'line-chat/v1/' + secrets.token_hex(24)
    async with db_connect() as db:
        await db.conn.execute("INSERT INTO media_objects(object_key,store_id) VALUES($1,$2)", key, client.id)
    await asyncio.to_thread(client.put, key, payload, mime)
    return key


async def collect_objects():
    if not os.getenv('R2_ACCOUNT_ID'):
        return
    client = await asyncio.to_thread(store)
    async with db_connect() as db:
        rows = await db.conn.fetch("""SELECT object_key FROM media_objects o
            WHERE store_id=$1 AND created_at<now()-interval '1 day'
            AND NOT EXISTS(SELECT FROM media_assets a WHERE a.object_key=o.object_key)
            ORDER BY created_at LIMIT 500""", client.id)
    # Keys are random, never reused, and linked immediately on successful upload.
    # Never hold a database connection during network I/O.
    failed = 0
    removed = []
    for row in rows:
        key = row['object_key']
        if not re.fullmatch(r'line-chat/v1/[a-f0-9]{48}', key):
            continue
        try:
            await asyncio.to_thread(client.remove, key)
        except Exception:
            log.warning("R2 미참조 파일 정리 실패")
            failed += 1
            if failed >= 3:
                break
        else:
            removed.append(key)
    if removed:
        async with db_connect() as db:
            await db.conn.execute("DELETE FROM media_objects WHERE object_key=ANY($1::text[]) AND store_id=$2",
                                  removed, client.id)
