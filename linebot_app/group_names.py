"""Persistent group-name cache using the existing metadata table."""
import json
import time
import logging
from .database import db_connect
from .line_utils import field
from .retry import retry_read

log = logging.getLogger(__name__)
REFRESH_SECONDS = 3600


async def group_name_for(chat_id, api, *, force=False, fallback=None):
    if not chat_id or not chat_id.startswith('group:'):
        return fallback
    key = f'group_name:{chat_id}'
    cached = {}
    try:
        async with db_connect() as db:
            row = await (await db.execute('SELECT value FROM bot_metadata WHERE key=?', (key,))).fetchone()
        if row:
            cached = json.loads(row['value'])
        if not force and time.time() - cached.get('checked_at', 0) < REFRESH_SECONDS:
            return cached.get('name') or fallback
        name = cached.get('name')
        try:
            summary = await retry_read(lambda: api.get_group_summary(chat_id.split(':', 1)[1]))
            actual = field(summary, 'group_name', 'groupName')
            if actual:
                name = actual
        except Exception:
            log.info('그룹 이름 조회 실패: 기존 이름 유지')
        async with db_connect() as db:
            await db.execute('INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, json.dumps({'name': name, 'checked_at': time.time()}, ensure_ascii=False)))
            await db.commit()
        return name or fallback
    except Exception:
        log.exception('그룹 이름 캐시 처리 실패')
        return cached.get('name') or fallback
