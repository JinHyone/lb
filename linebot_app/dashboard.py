"""Read-only authenticated dashboard routes."""
from .security import token_matches
from fastapi import APIRouter, Request, HTTPException
from .config import settings
from .database import db_connect
from .user_search import search_users
from .reports import meta, rows
router = APIRouter(prefix='/api/dashboard')

def authorize(request):
    expected=settings.admin_api_token
    supplied=request.headers.get('X-Admin-Token','')
    if not token_matches(expected, supplied):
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

@router.get('/progression')
async def progression(request: Request, user_id: str):
    authorize(request)
    from .personal import snapshot
    data=await snapshot(user_id)
    if data is None: raise HTTPException(409,'본방 미설정')
    return {k:v for k,v in data.items() if k not in {'leaders','name','threshold'}}

@router.get('/levels')
async def levels(request: Request):
    authorize(request)
    from .personal import progress
    async with db_connect() as db:
        data=await rows(db,"SELECT COALESCE(u.display_name,'이름 미확인') name,s.total_count,RANK() OVER(ORDER BY s.total_count DESC) rank FROM user_message_stats s LEFT JOIN users u USING(user_id) WHERE s.total_count>0 ORDER BY s.total_count DESC,s.user_id LIMIT 50")
    return {'levels':[dict(r,level=progress(r['total_count'])[0]) for r in data]}

from pydantic import BaseModel, Field
from .admin_actions import moderate

class ModerationRequest(BaseModel):
    user_id: str = Field(min_length=1,max_length=128)
    action: str
    reason: str = Field(min_length=1,max_length=500)

@router.post('/moderation')
async def moderation(request: Request, body: ModerationRequest):
    authorize(request)
    return await moderate(body.user_id,body.action,body.reason)

@router.get('/audit')
async def audit(request: Request):
    authorize(request)
    async with db_connect() as db:
        result=await rows(db,'SELECT a.action,a.reason,a.created_at,a.warning_id,COALESCE(u.display_name,a.target_id) name FROM admin_audit a LEFT JOIN users u ON u.user_id=a.target_id ORDER BY a.id DESC LIMIT 50')
    return {'entries':[dict(r) for r in result]}

@router.get('/system')
async def system_status(request: Request):
    authorize(request)
    from .monitoring import snapshot
    async with db_connect() as db:
        versions = await rows(db, 'SELECT version, applied_at FROM schema_migrations ORDER BY version')
    return dict(snapshot(), migrations=[dict(v) for v in versions])
