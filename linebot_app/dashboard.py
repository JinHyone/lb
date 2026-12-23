"""Read-only authenticated dashboard routes."""
import hmac
from fastapi import APIRouter, Request, HTTPException
from .config import settings
from .database import db_connect
from .user_search import search_users
from .reports import meta, rows
router = APIRouter(prefix='/api/dashboard')

def authorize(request):
    expected=settings.admin_api_token
    supplied=request.headers.get('X-Admin-Token','')
    if not expected or not supplied or not hmac.compare_digest(expected,supplied):
        raise HTTPException(403,'관리자 인증에 실패했습니다.')

@router.get('/users')
async def users(request: Request, q: str=''):
    authorize(request)
    return {'users': (await search_users(q))[:20]}

@router.get('/user')
async def user(request: Request, user_id: str):
    authorize(request)
    async with db_connect() as db:
        info=await rows(db,'SELECT display_name,first_seen,last_seen FROM users WHERE user_id=?',user_id)
        if not info: raise HTTPException(404,'사용자 없음')
        history=await rows(db,'SELECT old_name,new_name,changed_at FROM nickname_history WHERE user_id=? ORDER BY id DESC LIMIT 15',user_id)
        membership=await rows(db,'SELECT chat_name,event_type,occurred_at FROM membership_events WHERE user_id=? ORDER BY occurred_at DESC LIMIT 30',user_id)
        room=await meta(db,'main_stats_room')
        warnings=await rows(db,'SELECT created_at,active FROM moderation_warnings WHERE target_id=? AND chat_id=? ORDER BY id DESC LIMIT 30',user_id,room) if room else []
    return {'user':dict(info[0]),'nicknames':[dict(r) for r in history],'membership':[dict(r) for r in membership],'warnings':[dict(r) for r in warnings]}

@router.get('/settings')
async def configuration(request: Request):
    authorize(request)
    async with db_connect() as db:
        return {'main_room_configured':bool(await meta(db,'main_stats_room')),'admin_room_configured':bool(await meta(db,'admin_report_room')),'weekly_enabled':await meta(db,'weekly_enabled')=='true'}
