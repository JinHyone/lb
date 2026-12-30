"""Read-only authenticated dashboard routes."""
from typing import Literal, Annotated
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from .permissions import token_matches
from fastapi import APIRouter, Request, HTTPException, Query
from fastapi.responses import Response
from .config import settings
from .database import db_connect
from .services import search_users
from .reports import meta, rows
router = APIRouter(prefix='/api/dashboard')

def authorize(request):
    expected=settings.admin_api_token
    supplied=request.headers.get('X-Admin-Token','')
    if not token_matches(expected, supplied):
        raise HTTPException(403,'관리자 인증에 실패했습니다.')

@router.get('/users')
async def users(request: Request, q: str='', page: int=1, status: str='all'):
    authorize(request)
    from .services import verified_members
    if status not in ('all','active','inactive'): raise HTTPException(422,'잘못된 상태')
    ids=await verified_members(request.app.state.line_api) if status!='all' else None
    async with db_connect() as db:
        result=await db.conn.fetch("""SELECT u.user_id,u.display_name,u.last_seen,COALESCE(e.alias,'') alias FROM users u LEFT JOIN admin_user_edits e USING(user_id) WHERE ($1='' OR strpos(lower(COALESCE(u.display_name,'')),lower($1))>0 OR strpos(lower(u.user_id),lower($1))>0 OR strpos(lower(COALESCE(e.alias,'')),lower($1))>0 OR EXISTS(SELECT 1 FROM nickname_history h WHERE h.user_id=u.user_id AND (strpos(lower(h.old_name),lower($1))>0 OR strpos(lower(h.new_name),lower($1))>0))) AND ($2='all' OR ($2='active' AND u.user_id=ANY($3::text[])) OR ($2='inactive' AND NOT u.user_id=ANY($3::text[]))) ORDER BY u.last_seen DESC,u.user_id LIMIT 31 OFFSET $4""",q[:100],status,ids or [],max(0,page-1)*30)
    return {'users':[dict(r) for r in result[:30]],'more':len(result)>30}

@router.get('/user')
async def user(request: Request, user_id: str):
    authorize(request)
    async with db_connect() as db:
        info=await rows(db,'SELECT display_name,first_seen,last_seen FROM users WHERE user_id=?',user_id)
        if not info: raise HTTPException(404,'사용자 없음')
        history=await rows(db,'SELECT old_name,new_name,changed_at FROM nickname_history WHERE user_id=? ORDER BY id DESC LIMIT 15',user_id)
        membership=await rows(db,'SELECT chat_name,event_type,occurred_at FROM membership_events WHERE user_id=? ORDER BY occurred_at DESC LIMIT 30',user_id)
        room=await meta(db,'main_stats_room')
        warnings=await rows(db,'SELECT created_at,active,reason,cancelled_reason FROM moderation_warnings WHERE target_id=? AND chat_id=? ORDER BY id DESC LIMIT 30',user_id,room) if room else []
    return {'user':dict(info[0]),'nicknames':[dict(r) for r in history],'membership':[dict(r) for r in membership],'warnings':[dict(r) for r in warnings]}

@router.get('/user/message-rooms')
async def message_rooms(request: Request, user_id: str = Query(min_length=1, max_length=128)):
    authorize(request)
    async with db_connect() as db:
        room = await meta(db, 'main_stats_room')
        result = await db.conn.fetch("""SELECT r.chat_id, n.chat_name FROM
            (SELECT DISTINCT chat_id FROM messages WHERE user_id=$1) r
            LEFT JOIN LATERAL (SELECT chat_name FROM membership_events
              WHERE chat_id=r.chat_id AND nullif(chat_name,'') IS NOT NULL
              ORDER BY occurred_at DESC,id DESC LIMIT 1) n ON true
            ORDER BY (r.chat_id=$2) DESC NULLS LAST, coalesce(n.chat_name,r.chat_id)""", user_id, room)
    return {'rooms': [dict(r, is_main=r['chat_id']==room) for r in result], 'timezone': settings.timezone}


@router.get('/user/messages')
async def user_messages(request: Request, user_id: str = Query(min_length=1, max_length=128),
                        before: int | None = Query(default=None, gt=0, le=9223372036854775807),
                        scope: Literal['all', 'main'] = 'all',
                        state: Literal['normal', 'deleted', 'all'] = 'normal',
                        q: Annotated[str, Query(max_length=200)] = '',
                        kind: Annotated[str, Query(max_length=40)] = '',
                        room_id: Annotated[str, Query(max_length=160)] = '',
                        start: date | None = None, end: date | None = None):
    authorize(request)
    if start and end and start > end:
        raise HTTPException(422, '시작일은 종료일보다 늦을 수 없습니다.')
    if (start and start.year < 1900) or (end and not 1900 <= end.year <= 9998) or (start and start.year > 9998):
        raise HTTPException(422, '날짜 범위를 확인하세요.')
    zone = ZoneInfo(settings.timezone)
    def boundary(day):
        return datetime.combine(day, time.min, tzinfo=zone).astimezone(timezone.utc).isoformat()
    lower = boundary(start) if start else None
    upper = boundary(end + timedelta(days=1)) if end else None
    async with db_connect() as db:
        room = await meta(db, 'main_stats_room')
        if scope == 'main' and not room:
            raise HTTPException(409, '본방 미설정')
        if scope == 'main' and room_id and room_id != room:
            raise HTTPException(422, '대화방 범위를 확인하세요.')
        args = [user_id, before, room if scope == 'main' else None,
                None if state == 'all' else state == 'deleted']
        filters = []
        for value, condition in (
            (q.strip() or None, "strpos(lower(coalesce(m.message_text,'')),lower($%d))>0"),
            (kind or None, "m.message_type=$%d"),
            (room_id or None, "m.chat_id=$%d"),
            (lower, "m.created_at>=$%d"),
            (upper, "m.created_at<$%d"),
        ):
            if value is not None:
                args.append(value)
                filters.append(condition % len(args))
        extra = ''.join(' AND '+f for f in filters)
        result = await db.conn.fetch("""SELECT m.id,m.chat_id,m.message_type,m.message_text,m.created_at,
            m.unsent_at,mm.status AS media_status FROM messages m LEFT JOIN message_media mm ON mm.message_id=m.id
            WHERE m.user_id=$1 AND ($2::bigint IS NULL OR m.id<$2)
              AND ($3::text IS NULL OR m.chat_id=$3)
              AND ($4::boolean IS NULL OR ($4 AND m.unsent_at IS NOT NULL)
                   OR (NOT $4 AND m.unsent_at IS NULL))""" + extra +
            " ORDER BY m.id DESC LIMIT 31", *args)
    return {'messages': [dict(r, id=str(r['id']), is_main=r['chat_id'] == room) for r in result[:30]],
            'next_before': str(result[29]['id']) if len(result) > 30 else None}

@router.get('/message-media/{message_id}')
@router.get('/message-image/{message_id}')
async def message_image(request: Request, message_id: int, direct: bool=False):
    authorize(request)
    if not 0 < message_id <= 9223372036854775807:
        raise HTTPException(404, '이미지 없음')
    async with db_connect() as db:
        row = await db.conn.fetchrow("""SELECT mm.content_type,coalesce(mm.data,a.data) AS data,a.object_key,o.store_id FROM message_media mm
            LEFT JOIN media_assets a ON a.hash=mm.asset_hash
            LEFT JOIN media_objects o ON o.object_key=a.object_key
            WHERE mm.message_id=$1 AND mm.status='ready'""", message_id)
    from .chat_media import MEDIA_MIME_TYPES
    if not row or row['content_type'] not in MEDIA_MIME_TYPES:
        raise HTTPException(404, '미디어 없음')
    data = row['data']
    if data is None and row.get('object_key'):
        from .object_store import store
        try:
            client = await asyncio.to_thread(store)
            if client is None or row['store_id'] != client.id:
                raise RuntimeError()
            if direct:
                return {'url': client.url(row['object_key']), 'type': row['content_type'],
                        'download': client.url(row['object_key'], download=True)}
            data = await asyncio.to_thread(client.read, row['object_key'])
        except Exception:
            raise HTTPException(503, '미디어 저장소에 연결할 수 없습니다.') from None
    if data is None:
        raise HTTPException(404, '미디어 없음')
    return Response(content=bytes(data), media_type=row['content_type'],
                    headers={'Cache-Control':'private, no-store', 'X-Content-Type-Options':'nosniff'})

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
        data=await rows(db,"SELECT COALESCE(u.display_name,'이름 미확인') name,GREATEST(0,s.total_count+COALESCE(e.xp_offset,0)) total_count,RANK() OVER(ORDER BY GREATEST(0,s.total_count+COALESCE(e.xp_offset,0)) DESC) rank FROM user_message_stats s LEFT JOIN users u USING(user_id) LEFT JOIN admin_user_edits e USING(user_id) WHERE GREATEST(0,s.total_count+COALESCE(e.xp_offset,0))>0 ORDER BY total_count DESC,s.user_id LIMIT 50")
    return {'levels':[dict(r,level=progress(r['total_count'])[0]) for r in data]}

from pydantic import BaseModel, Field
from .services import moderate

class ModerationRequest(BaseModel):
    user_id: str = Field(min_length=1,max_length=128)
    action: str
    reason: str = Field(min_length=1,max_length=500)
    amount: int = Field(default=1, ge=1, le=100)

@router.post('/moderation')
async def moderation(request: Request, body: ModerationRequest):
    authorize(request)
    return await moderate(body.user_id,body.action,body.reason,body.amount)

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

from datetime import date
from .personal import required

class UserEdit(BaseModel):
    user_id: str = Field(min_length=1,max_length=128)
    field: Literal['alias','memo','total','daily','xp','level']
    value: str = Field(max_length=4000)
    reason: str = Field(min_length=1,max_length=500)
    day: date | None = None

@router.post('/user/edit')
async def edit_user(request: Request, body: UserEdit):
    authorize(request)
    uid=body.user_id
    async with db_connect() as db:
        async with db.conn.transaction():
            if not await db.conn.fetchval('SELECT EXISTS(SELECT 1 FROM users WHERE user_id=$1)',uid):
                raise HTTPException(404,'사용자 없음')
            await db.conn.execute('INSERT INTO user_message_stats(user_id,total_count) VALUES($1,0) ON CONFLICT DO NOTHING',uid)
            total=await db.conn.fetchval('SELECT total_count FROM user_message_stats WHERE user_id=$1 FOR UPDATE',uid)
            await db.conn.execute('INSERT INTO admin_user_edits(user_id) VALUES($1) ON CONFLICT DO NOTHING',uid)
            edit=await db.conn.fetchrow('SELECT * FROM admin_user_edits WHERE user_id=$1 FOR UPDATE',uid)
            field=body.field
            if field in ('alias','memo'):
                if field=='alias' and len(body.value)>100: raise HTTPException(422,'표시 이름은 100자 이하')
                before=edit[field]; after=body.value
                await db.conn.execute(f'UPDATE admin_user_edits SET {field}=$2 WHERE user_id=$1',uid,after)
            else:
                try: n=int(body.value)
                except ValueError: raise HTTPException(422,'정수를 입력하세요.')
                if not 0<=n<=1000000000: raise HTTPException(422,'0~10억 범위')
                xp=max(0,total+edit['xp_offset'])
                if field in ('xp','level'):
                    if field=='level' and not 1<=n<=10000: raise HTTPException(422,'수정 가능 레벨 1~10000')
                    before=xp; after=n if field=='xp' else sum(required(i) for i in range(1,n))
                    await db.conn.execute('UPDATE admin_user_edits SET xp_offset=$2 WHERE user_id=$1',uid,after-total)
                else:
                    before=total
                    if field=='daily':
                        from .reports import today
                        if body.day is None or body.day>today(): raise HTTPException(422,'유효한 날짜 필요')
                        before=await db.conn.fetchval('SELECT message_count FROM daily_user_message_stats WHERE user_id=$1 AND activity_date=$2',uid,body.day) or 0
                        new_total=total+n-before
                        if new_total<0: raise HTTPException(422,'누적 채팅 수보다 큰 차감')
                        await db.conn.execute('INSERT INTO daily_user_message_stats VALUES($1,$2,$3) ON CONFLICT(user_id,activity_date) DO UPDATE SET message_count=excluded.message_count',uid,body.day,n)
                    else: new_total=n
                    after=n
                    await db.conn.execute('UPDATE user_message_stats SET total_count=$2 WHERE user_id=$1',uid,new_total)
                    await db.conn.execute('UPDATE admin_user_edits SET xp_offset=$2 WHERE user_id=$1',uid,xp-new_total)
            await db.conn.execute('INSERT INTO admin_data_audit(user_id,field,before_value,after_value,reason) VALUES($1,$2,$3,$4,$5)',uid,field+(':'+str(body.day) if field=='daily' else ''),str(before),str(after),body.reason)
    return {'ok':True}

@router.get('/user/edits')
async def user_edits(request: Request,user_id: str):
    authorize(request)
    async with db_connect() as db:
        edit=await db.conn.fetchrow('SELECT alias,memo FROM admin_user_edits WHERE user_id=$1',user_id)
        audit=await db.conn.fetch('SELECT field,before_value,after_value,reason,created_at FROM admin_data_audit WHERE user_id=$1 ORDER BY id DESC LIMIT 100',user_id)
    return {'alias':edit['alias'] if edit else '', 'memo':edit['memo'] if edit else '', 'audit':[dict(r) for r in audit]}

@router.get('/fun')
async def fun_dashboard(request: Request, kind: str='keywords', user_id: str=''):
    authorize(request)
    from .fun_reports import report
    commands={'keywords':'/키워드분석 7','growth':'/성장'}
    if kind not in commands or (kind=='growth' and not user_id): raise HTTPException(422,'조회 대상 확인')
    return await report(commands[kind],user_id,'성장 기록',request.app.state.line_api)

@router.get('/keyword-settings')
async def get_keyword_settings(request: Request):
    authorize(request)
    from .fun_reports import keyword_settings, _kiwi
    import asyncio
    async with db_connect() as db:
        config=await keyword_settings(db)
    return {**config,'kiwi':await asyncio.to_thread(_kiwi,tuple(config['dictionary'])) is not None}

@router.post('/keyword-settings')
async def save_keyword_settings(request: Request):
    authorize(request)
    import json, unicodedata, re
    body=await request.json()
    if not isinstance(body,dict): raise HTTPException(422,'잘못된 설정')
    config={}
    for field in ('excluded','dictionary'):
        values=body.get(field)
        if not isinstance(values,list) or len(values)>300 or any(not isinstance(v,str) for v in values): raise HTTPException(422,'최대 300개 단어')
        words=[unicodedata.normalize('NFKC',v).strip().lower() for v in values]
        if any(not re.fullmatch(r'[가-힣a-z0-9 ]{2,40}',w) for w in words): raise HTTPException(422,'단어는 2~40자의 한글, 영문, 숫자만 가능')
        config[field]=sorted(set(words))
    async with db_connect() as db:
        await db.conn.execute("INSERT INTO bot_metadata(key,value) VALUES('keyword_analysis_settings',$1) ON CONFLICT(key) DO UPDATE SET value=excluded.value",json.dumps(config,ensure_ascii=False))
    from .keyword_index import notify_index
    notify_index()
    return config

@router.get('/user/account-status')
async def account_status(request: Request, user_id: str):
    authorize(request)
    async with db_connect() as db:
        row=await db.conn.fetchrow("""SELECT c.status,c.checked_at FROM users u
            LEFT JOIN line_account_checks c USING(user_id) WHERE u.user_id=$1""",user_id)
    if not row: raise HTTPException(404,'사용자 없음')
    return dict(row)


@router.post('/user/account-status/check')
async def check_user_account(request: Request, user_id: str):
    authorize(request)
    async with db_connect() as db:
        if not await db.conn.fetchval("SELECT 1 FROM users WHERE user_id=$1",user_id):
            raise HTTPException(404,'사용자 없음')
    from .account_status import check_account
    return {"status":await check_account(request.app.state.line_api,user_id)}

@router.get('/chat/rooms')
async def chat_rooms(request: Request, q: Annotated[str, Query(max_length=100)] = ''):
    authorize(request)
    async with db_connect() as db:
        main = await meta(db, 'main_stats_room')
        result = await db.conn.fetch("""SELECT r.chat_id,r.last_id,r.last_at,n.chat_name FROM
            (SELECT DISTINCT ON (chat_id) chat_id,id AS last_id,created_at AS last_at
             FROM messages ORDER BY chat_id,id DESC) r
            LEFT JOIN LATERAL (SELECT chat_name FROM membership_events WHERE chat_id=r.chat_id
                AND nullif(chat_name,'') IS NOT NULL ORDER BY occurred_at DESC,id DESC LIMIT 1) n ON true
            WHERE ($2::text='' OR strpos(lower(coalesce(n.chat_name,'')),lower($2))>0
                OR strpos(lower(r.chat_id),lower($2))>0 OR (r.chat_id=$1 AND strpos('본방', $2)>0))
            ORDER BY (r.chat_id=$1) DESC NULLS LAST,r.last_id DESC LIMIT 300""", main, q.strip())
    return {'rooms':[dict(r, last_id=str(r['last_id']), is_main=r['chat_id']==main) for r in result],
            'timezone':settings.timezone, 'main_room':main}


@router.get('/chat/messages')
async def chat_messages(request: Request,
                        before: int | None = Query(default=None, gt=0, le=9223372036854775807),
                        user_id: Annotated[str, Query(max_length=128)] = '',
                        room_id: Annotated[str, Query(max_length=160)] = '',
                        q: Annotated[str, Query(max_length=200)] = '',
                        kind: Annotated[str, Query(max_length=40)] = '',
                        state: Literal['normal','deleted','all'] = 'all',
                        day: date | None = None):
    authorize(request)
    if day and not 1900 <= day.year <= 9998:
        raise HTTPException(422, '날짜 범위를 확인하세요.')
    zone = ZoneInfo(settings.timezone)
    lower = datetime.combine(day,time.min,tzinfo=zone).astimezone(timezone.utc).isoformat() if day else None
    upper = datetime.combine(day+timedelta(days=1),time.min,tzinfo=zone).astimezone(timezone.utc).isoformat() if day else None
    async with db_connect() as db:
        main = await meta(db, 'main_stats_room')
        args = [before]
        conditions = ['($1::bigint IS NULL OR m.id<$1)']
        for value, predicate in (
            (user_id or None, 'm.user_id=$%d'),
            (room_id or None, 'm.chat_id=$%d'),
            (q.strip() or None, "strpos(lower(coalesce(m.message_text,'')),lower($%d))>0"),
            (kind or None, 'm.message_type=$%d'),
            (lower, 'm.created_at>=$%d'), (upper, 'm.created_at<$%d'),
        ):
            if value is not None:
                args.append(value)
                conditions.append(predicate % len(args))
        if state != 'all':
            conditions.append('m.unsent_at IS '+('NOT NULL' if state=='deleted' else 'NULL'))
        sql = """SELECT m.id,m.user_id,m.chat_id,m.message_type,m.message_text,m.created_at,m.unsent_at,
            mm.status AS media_status,coalesce(nullif(e.alias,''),u.display_name) AS sender_name,
            n.chat_name AS room_name
            FROM messages m LEFT JOIN message_media mm ON mm.message_id=m.id
            LEFT JOIN users u ON u.user_id=m.user_id LEFT JOIN admin_user_edits e ON e.user_id=m.user_id
            LEFT JOIN LATERAL (SELECT chat_name FROM membership_events WHERE chat_id=m.chat_id
              AND nullif(chat_name,'') IS NOT NULL ORDER BY occurred_at DESC,id DESC LIMIT 1) n ON true
            WHERE """ + ' AND '.join(conditions) + ' ORDER BY m.id DESC LIMIT 41'
        result = await db.conn.fetch(sql, *args)
    return {'messages':[dict(r,id=str(r['id']),is_main=r['chat_id']==main) for r in result[:40]],
            'next_before':str(result[39]['id']) if len(result)>40 else None}

# Limit concurrent image decoding and large database reads.
import asyncio
_thumbnail_slots = asyncio.Semaphore(3)


@router.get('/message-thumbnail/{message_id}')
async def message_thumbnail(request: Request, message_id: int):
    authorize(request)
    if not 0 < message_id <= 9223372036854775807:
        raise HTTPException(404, '이미지 없음')
    from .chat_media import IMAGE_MIME_TYPES
    from .chat_thumbnails import make_thumbnail
    async with _thumbnail_slots:
        async with db_connect() as db:
            row = await db.conn.fetchrow("""SELECT mm.content_type,mm.asset_hash,
                coalesce(a.thumbnail,mm.data,a.data) AS data, a.thumbnail IS NOT NULL AS cached
                FROM message_media mm LEFT JOIN media_assets a ON a.hash=mm.asset_hash
                WHERE mm.message_id=$1 AND mm.status='ready'""", message_id)
        if not row or row['content_type'] not in IMAGE_MIME_TYPES or row['data'] is None:
            raise HTTPException(404, '이미지 없음')
        preview = bytes(row['data']) if row['cached'] else await asyncio.to_thread(make_thumbnail, bytes(row['data']))
        if (preview and not row['cached'] and row['asset_hash'] and len(preview)<len(row['data'])):
            async with db_connect() as db:
                await db.conn.execute("UPDATE media_assets SET thumbnail=$1 WHERE hash=$2 AND thumbnail IS NULL",
                                      preview, row['asset_hash'])
    if preview is None:
        raise HTTPException(415, '미리보기를 만들 수 없습니다.')
    return Response(content=preview, media_type='image/jpeg',
                    headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})
