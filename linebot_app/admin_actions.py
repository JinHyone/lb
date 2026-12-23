"""Transactional web moderation, with durable audit records."""
from datetime import datetime, timezone
from fastapi import HTTPException
from .database import db_connect

async def moderate(user_id, action, reason):
    reason=reason.strip()
    if action not in ('warn','cancel') or not reason or len(reason)>500:
        raise HTTPException(422,'작업 및 사유를 확인해 주세요.')
    now=datetime.now(timezone.utc).isoformat()
    async with db_connect() as db:
        async with db.conn.transaction():
            room=await db.conn.fetchval("SELECT value FROM bot_metadata WHERE key='main_stats_room'")
            if not room: raise HTTPException(409,'본방 미설정')
            if not await db.conn.fetchval('SELECT 1 FROM users WHERE user_id=$1',user_id):
                raise HTTPException(404,'사용자 없음')
            if action=='warn':
                wid=await db.conn.fetchval('INSERT INTO moderation_warnings(chat_id,target_id,issuer_id,created_at) VALUES($1,$2,$3,$4) RETURNING id',room,user_id,'web-admin',now)
            else:
                wid=await db.conn.fetchval('UPDATE moderation_warnings SET active=FALSE,cancelled_by=$3,cancelled_at=$4 WHERE id=(SELECT id FROM moderation_warnings WHERE chat_id=$1 AND target_id=$2 AND active ORDER BY id DESC LIMIT 1 FOR UPDATE) AND active RETURNING id',room,user_id,'web-admin',now)
                if wid is None: raise HTTPException(409,'취소할 경고 없음')
            await db.conn.execute('INSERT INTO admin_audit(action,target_id,reason,created_at,warning_id) VALUES($1,$2,$3,$4,$5)',action,user_id,reason,now,wid)
    return {'ok':True,'warning_id':wid}
