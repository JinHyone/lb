"""Serialize role permission updates without changing role identification."""

import json
from .command_registry import DELEGABLE
import hmac


async def update_role_permission(role, command, enabled):
    from .database import db_connect
    if role not in {'부방장', '여자', '남자미클', '남자노미클'} or command not in DELEGABLE:
        raise ValueError('Invalid role or command')
    async with db_connect() as db:
        async with db.conn.transaction():
            await db.execute("INSERT INTO bot_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO NOTHING", ('role_permissions', '{}'))
            row = await (await db.execute('SELECT value FROM bot_metadata WHERE key=? FOR UPDATE', ('role_permissions',))).fetchone()
            data = json.loads(row[0])
            if not isinstance(data, dict):
                raise ValueError('Invalid stored role permissions')
            granted = set(data.get(role, []))
            if enabled:
                granted.add(command)
            else:
                granted.discard(command)
            data[role] = sorted(granted)
            await db.execute('UPDATE bot_metadata SET value=? WHERE key=?', (json.dumps(data, ensure_ascii=False), 'role_permissions'))


# security
"""Shared constant-time token comparison, including non-ASCII inputs."""

def token_matches(expected: str | None, supplied: str | None) -> bool:
    if not expected or not supplied:
        return False
    return hmac.compare_digest(expected.encode("utf-8"), supplied.encode("utf-8"))
