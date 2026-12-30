"""Dashboard queries and reversible management operations."""
import json
from datetime import timedelta
from typing import Literal
from fastapi import APIRouter, Request, HTTPException, Depends, Query
from pydantic import BaseModel, Field
from .dashboard import authorize
from .database import db_connect
from . import reports, permissions as perm, monitoring
from .config import settings

async def guard(request: Request):
    authorize(request)

router = APIRouter(prefix="/api/dashboard/console", dependencies=[Depends(guard)])

MIGRATION = """
ALTER TABLE admin_user_edits ADD COLUMN IF NOT EXISTS important boolean NOT NULL DEFAULT false;
CREATE TABLE console_backups(id bigserial PRIMARY KEY, label text NOT NULL, at timestamptz DEFAULT now(), data jsonb NOT NULL);
CREATE TABLE console_changes(id bigserial PRIMARY KEY, kind text, target text, old_data jsonb, new_data jsonb, at timestamptz DEFAULT clock_timestamp());
CREATE FUNCTION console_track() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE item jsonb := coalesce(to_jsonb(NEW),to_jsonb(OLD));
BEGIN
 IF TG_OP='UPDATE' AND to_jsonb(NEW)=to_jsonb(OLD) THEN RETURN NULL; END IF;
 IF TG_TABLE_NAME='bot_metadata' AND item->>'key' !~ '^(role_emoji_|activity_|welcome:|role_permissions$|weekly_enabled$|main_stats_room$|admin_report_room$|command_cooldown_settings$|keyword_analysis_settings$)' THEN RETURN NULL; END IF;
 INSERT INTO console_changes(kind,target,old_data,new_data) VALUES(TG_TABLE_NAME,
 coalesce(item->>'key',item->>'subject',item->>'keyword',item->>'user_id'),to_jsonb(OLD),to_jsonb(NEW));
 RETURN NULL;
END $$;
CREATE TRIGGER console_meta AFTER INSERT OR UPDATE OR DELETE ON bot_metadata FOR EACH ROW EXECUTE FUNCTION console_track();
CREATE TRIGGER console_rules AFTER INSERT OR UPDATE OR DELETE ON command_access_rules FOR EACH ROW EXECUTE FUNCTION console_track();
CREATE TRIGGER console_replies AFTER INSERT OR UPDATE OR DELETE ON keyword_reactions FOR EACH ROW EXECUTE FUNCTION console_track();
CREATE TRIGGER console_flags AFTER UPDATE OF important ON admin_user_edits FOR EACH ROW EXECUTE FUNCTION console_track();
"""

@router.get("/people")
async def people(q: str='', role: str='', warnings: int=Query(0,ge=0), minimum:int=Query(0,ge=0),
                 maximum:int=Query(1000000000,ge=0), important:bool=False, page:int=Query(1,ge=1,le=100000)):
    async with db_connect() as db:
        emojis=await perm.load_role_emojis(db)
        main=await reports.meta(db,'main_stats_room')
        rows=await db.conn.fetch("""WITH people AS (
            SELECT u.user_id,u.display_name,u.last_seen,e.alias,e.memo,coalesce(e.important,false) important,
            coalesce(s.total_count,0) total, greatest(0,coalesce(s.total_count,0)+coalesce(e.xp_offset,0)) xp,
            (SELECT event_type FROM membership_events m WHERE m.user_id=u.user_id AND m.chat_id=$1 ORDER BY occurred_at DESC,id DESC LIMIT 1) membership,
            (SELECT count(*) FROM moderation_warnings w WHERE w.target_id=u.user_id AND active AND chat_id=$1) warnings,
            coalesce(sum(d.message_count) FILTER(WHERE d.activity_date>$2::date-7),0)::bigint recent,
            coalesce(sum(d.message_count) FILTER(WHERE d.activity_date<=$2::date-7),0)::bigint previous
            FROM users u LEFT JOIN admin_user_edits e USING(user_id) LEFT JOIN user_message_stats s USING(user_id)
            LEFT JOIN daily_user_message_stats d ON d.user_id=u.user_id AND d.activity_date BETWEEN $2::date-13 AND $2
            WHERE ($3='' OR strpos(lower(concat_ws(' ',u.user_id,u.display_name,e.alias,e.memo)),lower($3))>0 OR
            EXISTS(SELECT 1 FROM nickname_history h WHERE h.user_id=u.user_id AND strpos(lower(h.old_name),lower($3))>0))
            AND ($4='' OR ($5<>'' AND strpos(u.display_name,$5)>0)) AND (NOT $6 OR e.important)
            GROUP BY u.user_id,e.user_id,s.user_id)
            SELECT * FROM people WHERE warnings >= $7 AND recent BETWEEN $8 AND $9
            ORDER BY important DESC,recent DESC,user_id LIMIT 31 OFFSET $10""",
            main,reports.today(),q.strip()[:100],role,emojis.get(role,''),important,warnings,minimum,maximum,(page-1)*30)
        from .personal import progress
        return dict(more=len(rows)>30, users=[dict(r,level=progress(r['xp'])[0],roles=[k for k,v in emojis.items() if v and v in (r['display_name'] or '')]) for r in rows[:30]])

class Batch(BaseModel):
    ids:list[str]=Field(min_length=1,max_length=50)
    action:Literal['memo','important','access']
    value:str=Field(max_length=4000)
    command:str=''
    preview:bool=True
    expected:list[dict]|None=None

async def write_rule(conn,scope,subject,key,value):
    if key not in perm.command_catalog().values() or scope not in ('role','user') or (scope=='role' and subject not in perm.ASSIGNABLE_ROLES):
        raise HTTPException(422,'변경할 수 없는 권한입니다.')
    if value is None:
        await conn.execute('DELETE FROM command_access_rules WHERE scope=$1 AND subject=$2 AND command=$3',scope,subject,key)
    else:
        await conn.execute("""INSERT INTO command_access_rules(scope,subject,command,enabled) VALUES($1,$2,$3,$4)
          ON CONFLICT(scope,subject,command) DO UPDATE SET enabled=excluded.enabled""",scope,subject,key,value)

@router.post("/batch")
async def batch(body:Batch):
    if body.action=='access' and body.command not in perm.command_catalog().values():
        raise HTTPException(422,'변경할 수 없는 명령어입니다.')
    if body.action!='memo' and body.value not in (['허용','차단','기본'] if body.action=='access' else ['표시','해제']):
        raise HTTPException(422,'설정값을 확인하세요.')
    async with db_connect() as db, db.conn.transaction():
        c=db.conn
        if not body.preview:
            await c.execute('LOCK TABLE command_access_rules,admin_user_edits IN SHARE ROW EXCLUSIVE MODE')
        emojis=await perm.load_role_emojis(db)
        legacy=perm.parse_role_permissions(await reports.meta(db,'role_permissions'))
        changes=[]
        for uid in sorted(set(body.ids)):
            u=await c.fetchrow("SELECT display_name,coalesce(memo,'') memo,coalesce(important,false) important FROM users LEFT JOIN admin_user_edits USING(user_id) WHERE user_id=$1",uid)
            if not u: raise HTTPException(404,'사용자 없음')
            change=dict(id=uid,name=u['display_name'] or uid)
            if body.action=='access':
                identity=perm.identity_for(uid,u['display_name'],emojis,legacy,settings.admin_user_ids)
                rows=list(await c.fetch("SELECT * FROM command_access_rules WHERE (scope='user' AND subject=$1) OR (scope='role' AND subject=ANY($2::text[]))",uid,identity['roles']))
                before=perm.command_statuses(identity,rows,uid)
                key=body.command
                retained=[r for r in rows if not (r['scope']=='user' and r['command']==key)]
                old=next((r['enabled'] for r in rows if r['scope']=='user' and r['command']==key),None)
                value={'허용':True,'차단':False,'기본':None}[body.value]
                if value is not None: retained.append(dict(scope='user',subject=uid,command=key,enabled=value))
                after=perm.command_statuses(identity,retained,uid)
                def label(v): return ('허용' if v['allowed'] else '차단')+' · '+v['source']
                change.update(before=label(before[key]),after=label(after[key]),old=old,new=value,
                              related=[k for k in before if k!=key and before[k]!=after[k]])
                if not body.preview: await write_rule(c,'user',uid,key,value)
            else:
                field=body.action
                value=body.value if field=='memo' else body.value=='표시'
                change.update(before=str(u[field]),after=str(value))
                if not body.preview:
                    await c.execute(f"INSERT INTO admin_user_edits(user_id,{field}) VALUES($1,$2) ON CONFLICT(user_id) DO UPDATE SET {field}=excluded.{field}",uid,value)
                    if field=='memo':
                        await c.execute("INSERT INTO admin_data_audit(user_id,field,before_value,after_value,reason) VALUES($1,'memo',$2,$3,'일괄 관리')",uid,u[field],value)
            changes.append(change)
        if not body.preview and changes!=body.expected: raise HTTPException(409,'정보가 변경됐습니다. 다시 미리 보세요.')
        return changes

@router.get('/insights')
async def insights(days:Literal['7','30']='7'):
    n=int(days)
    end=reports.today()
    start=end-timedelta(days=n-1)
    async with db_connect() as db:
        room=await reports.meta(db,'main_stats_room')
        if not room: raise HTTPException(409,'본방을 먼저 설정하세요.')
        c=db.conn
        events=await c.fetch("""SELECT (created_at::timestamptz AT TIME ZONE $1)::date AS day,reason,active,count(*) n
          FROM moderation_warnings WHERE chat_id=$2 AND created_at>=$3 GROUP BY 1,2,3 ORDER BY 1 DESC""",settings.timezone,room,reports.stamp(start))
        trends=await c.fetch("""SELECT coalesce(u.display_name,d.user_id) name,d.user_id,
          coalesce(sum(d.message_count) FILTER(WHERE activity_date>=$1),0)::bigint recent,
          coalesce(sum(d.message_count) FILTER(WHERE activity_date<$1),0)::bigint previous
          FROM daily_user_message_stats d LEFT JOIN users u USING(user_id)
          WHERE activity_date BETWEEN $2 AND $3 GROUP BY d.user_id,u.display_name ORDER BY recent DESC""",start,start-timedelta(days=n),end)
    payload=await reports.activity(room,'본방',n)
    return dict(heat=payload['hourly'],events=[dict(r) for r in events],trends=[dict(r) for r in trends])

@router.get('/timeline')
async def timeline(uid:str='',kind:str='',page:int=Query(1,ge=1,le=10000)):
    async with db_connect() as db:
        rows=await db.conn.fetch("""WITH events AS (
          SELECT occurred_at::timestamptz at,user_id,'입퇴장' kind,concat_ws(' · ',chat_name,CASE event_type WHEN 'joined' THEN '입장' ELSE '퇴장' END) info,NULL::text undo FROM membership_events
          UNION ALL SELECT changed_at::timestamptz,user_id,'닉네임',old_name||' → '||new_name,NULL FROM nickname_history
          UNION ALL SELECT created_at::timestamptz,target_id,'경고',concat_ws(' · ',issuer_id,reason),NULL FROM moderation_warnings
          UNION ALL SELECT cancelled_at::timestamptz,target_id,'경고 취소',concat_ws(' · ',cancelled_by,cancelled_reason),NULL FROM moderation_warnings WHERE cancelled_at IS NOT NULL
          UNION ALL SELECT created_at,user_id,'정보 수정',field||' · '||before_value||' → '||after_value||' ('||reason||')','u'||id FROM admin_data_audit
          UNION ALL SELECT at,target,CASE kind WHEN 'command_access_rules' THEN '권한' WHEN 'admin_user_edits' THEN '중요 표시' ELSE '설정' END,
          CASE kind WHEN 'command_access_rules' THEN coalesce(new_data,old_data)->>'command' WHEN 'keyword_reactions' THEN '자동 응답' ELSE target END
          ||' · '||coalesce(old_data->>'enabled',old_data->>'important',old_data->>'value',old_data->>'updated_at','기본')||' → '||
          coalesce(new_data->>'enabled',new_data->>'important',new_data->>'value',new_data->>'updated_at','기본'),
          CASE WHEN kind='command_access_rules' OR (kind='bot_metadata' AND target~'^(welcome:|weekly_enabled$|command_cooldown_settings$|keyword_analysis_settings$)') THEN 'c'||id END FROM console_changes
          UNION ALL SELECT created_at,NULL,'운영',action||' · '||target,NULL FROM dashboard_ops_audit
        ) SELECT at,e.user_id,coalesce(u.display_name,e.user_id,'운영자') name,kind,info,undo FROM events e LEFT JOIN users u USING(user_id)
        WHERE ($1='' OR e.user_id=$1) AND ($2='' OR kind=$2) ORDER BY at DESC,info,undo LIMIT 51 OFFSET $3""",uid,kind,(page-1)*50)
        return [dict(r) for r in rows]

def conflict():
    raise HTTPException(409,'이후 변경된 값이 있어 되돌릴 수 없습니다.')

@router.post('/undo/{token}')
async def undo(token:str):
    if len(token)>18 or not token[1:].isdigit() or token[0] not in 'uc': raise HTTPException(422,'잘못된 기록')
    async with db_connect() as db,db.conn.transaction():
        c=db.conn
        if token.startswith('c'):
            r=await c.fetchrow("SELECT * FROM console_changes WHERE id=$1",int(token[1:]))
            if not r: conflict()
            old,new=[json.loads(r[k] or 'null') for k in ('old_data','new_data')]
            if r['kind']=='command_access_rules':
                await c.execute('LOCK TABLE command_access_rules IN SHARE ROW EXCLUSIVE MODE')
                args=[(new or old)[k] for k in ('scope','subject','command')]
                current=await c.fetchval("SELECT to_jsonb(a) FROM command_access_rules a WHERE scope=$1 AND subject=$2 AND command=$3",*args)
                if json.loads(current or 'null')!=new: conflict()
                await write_rule(c,*args,old and old['enabled'])
            elif r['kind']=='bot_metadata' and (r['target'].startswith('welcome:') or r['target'] in ('weekly_enabled','command_cooldown_settings','keyword_analysis_settings')):
                await c.execute('LOCK TABLE bot_metadata IN SHARE ROW EXCLUSIVE MODE')
                if await reports.meta(db,r['target'])!=(new and new['value']): conflict()
                if old: await reports.put(db,r['target'],old['value'])
                else: await c.execute('DELETE FROM bot_metadata WHERE key=$1',r['target'])
            else: conflict()
        else:
            r=await c.fetchrow('SELECT * FROM admin_data_audit WHERE id=$1',int(token[1:]))
            if not r: conflict()
            uid=r['user_id']
            field,_,day=r['field'].partition(':')
            total=await c.fetchval('SELECT total_count FROM user_message_stats WHERE user_id=$1 FOR UPDATE',uid)
            edit=await c.fetchrow('SELECT * FROM admin_user_edits WHERE user_id=$1 FOR UPDATE',uid)
            if not edit: conflict()
            if field in ('alias','memo'):
                if edit[field]!=r['after_value']: conflict()
                await c.execute(f'UPDATE admin_user_edits SET {field}=$2 WHERE user_id=$1',uid,r['before_value'])
            else:
                from datetime import date
                if total is None: conflict()
                xp=max(0,total+edit['xp_offset'])
                old,new=int(r['before_value']),int(r['after_value'])
                if field in ('xp','level'):
                    if xp!=new: conflict()
                    xp=old
                elif field in ('total','daily'):
                    if field=='daily':
                        d=date.fromisoformat(day)
                        if await c.fetchval('SELECT message_count FROM daily_user_message_stats WHERE user_id=$1 AND activity_date=$2 FOR UPDATE',uid,d)!=new: conflict()
                        await c.execute('UPDATE daily_user_message_stats SET message_count=$3 WHERE user_id=$1 AND activity_date=$2',uid,d,old)
                    elif total!=new: conflict()
                    total+=old-new
                    if total<0: conflict()
                    await c.execute('UPDATE user_message_stats SET total_count=$2 WHERE user_id=$1',uid,total)
                else: conflict()
                await c.execute('UPDATE admin_user_edits SET xp_offset=$2 WHERE user_id=$1',uid,xp-total)
            await c.execute("INSERT INTO admin_data_audit(user_id,field,before_value,after_value,reason) VALUES($1,$2,$3,$4,$5)",uid,r['field'],r['after_value'],r['before_value'],'되돌리기 '+token)
        await c.execute("INSERT INTO dashboard_ops_audit(action,target) VALUES('되돌리기',$1)",token)
    return {'ok':True}

FILTER="key ~ '^(role_emoji_|activity_|welcome:|role_permissions$|weekly_enabled$|admin_report_room$|command_cooldown_settings$|keyword_analysis_settings$)'"
TABLES={'bot_metadata':'key,value','command_access_rules':'scope,subject,command,enabled',
        'keyword_reactions':'chat_id,keyword,updated_at',
        'keyword_reaction_items':'media_key,chat_id,keyword,position,item_type,text_content,sticker_package_id,sticker_id,image_data,content_type'}

async def snapshot(c,label):
    fields=[f"'{t}',(SELECT jsonb_agg(to_jsonb(x)) FROM {t} x "+('WHERE '+FILTER if t=='bot_metadata' else '')+")" for t in TABLES]
    return await c.fetchval("INSERT INTO console_backups(label,data) SELECT $1,jsonb_build_object("+','.join(fields)+") RETURNING id",label)

@router.get('/backups')
async def backups():
    async with db_connect() as db:
        return [dict(r) for r in await db.conn.fetch("SELECT id,label,at,pg_column_size(data) bytes FROM console_backups ORDER BY id DESC LIMIT 100")]

@router.post('/backups')
async def backup(label:str=Query(min_length=1,max_length=80),restore:int=Query(0,ge=0)):
    async with db_connect() as db,db.conn.transaction():
        c=db.conn
        if restore:
            await c.execute('LOCK TABLE '+','.join(TABLES)+' IN SHARE ROW EXCLUSIVE MODE')
            if not await c.fetchval('SELECT 1 FROM console_backups WHERE id=$1',restore): conflict()
        saved=await snapshot(c,'복원 직전 · '+str(restore) if restore else label)
        if restore:
            for t in reversed(TABLES):
                await c.execute('DELETE FROM '+t+(' WHERE '+FILTER if t=='bot_metadata' else ''))
            for t,cols in TABLES.items():
                await c.execute(f"""INSERT INTO {t}({cols}) SELECT {cols} FROM jsonb_populate_recordset(NULL::{t},
                    (SELECT nullif(data->'{t}','null'::jsonb) FROM console_backups WHERE id=$1))""",restore)
        await c.execute('INSERT INTO dashboard_ops_audit(action,target) VALUES($1,$2)','설정 복원' if restore else '설정 백업',str(restore or saved))
        return {'id':saved}

@router.get('/health')
async def health(deep:bool=False):
    from time import monotonic
    from .activity_config import read_activity
    alerts={}
    start=monotonic()
    try:
        async with db_connect() as db:
            c=db.conn
            await c.fetchval('SELECT 1')
            latency=round((monotonic()-start)*1000,1)
            main=await reports.meta(db,'main_stats_room')
            if not main: alerts['본방 미설정']=1
            if await reports.meta(db,'weekly_enabled')=='true' and not await reports.meta(db,'admin_report_room'):
                alerts['주간 보고 수신방 미설정']=1
            roles=await perm.load_role_emojis(db)
            for role,emoji in roles.items():
                try: perm.validate_role_emoji(role,emoji,roles,admin=True)
                except ValueError: alerts[role+' 이모티콘 충돌']=1
            activity=await read_activity(db)
            alerts['소통 그룹 이모티콘 중복']=len(set(activity['male_emojis'])&set(activity['female_emojis']))
            alerts['경고 누적 사용자']=await c.fetchval("SELECT count(*) FROM (SELECT target_id FROM moderation_warnings WHERE active AND chat_id=$1 GROUP BY target_id HAVING count(*) >= $2) t",main,settings.warning_alert_threshold)
            alerts['미디어 저장 실패']=await c.fetchval("SELECT count(*) FROM message_media WHERE status='failed'")
            if deep:
                alerts['누적·일별 합계 차이 (수동 수정 포함)']=await c.fetchval("""SELECT count(*) FROM user_message_stats FULL JOIN
                  (SELECT user_id,sum(message_count) n FROM daily_user_message_stats GROUP BY user_id) d USING(user_id)
                  WHERE coalesce(total_count,0)<>coalesce(n,0)""")
                from .line_utils import utc_now
                cutoff = (utc_now()-timedelta(days=settings.media_retention_days)).isoformat() if settings.media_retention_days else None
                alerts['이미지 데이터 누락']=await c.fetchval("""SELECT count(*) FROM messages m LEFT JOIN message_media mm ON mm.message_id=m.id
                  WHERE message_type='image' AND ($1::text IS NULL OR m.created_at >= $1)
                  AND (mm.message_id IS NULL OR (status='ready' AND mm.data IS NULL AND mm.asset_hash IS NULL))""",cutoff)
                alerts['서로 다른 직급 권한이 충돌하는 사용자']=await c.fetchval("""SELECT count(DISTINCT user_id) FROM
                 (SELECT u.user_id,a.command FROM users u JOIN bot_metadata b ON b.key LIKE 'role_emoji_%' AND b.value<>'' AND strpos(u.display_name,b.value)>0
                  JOIN command_access_rules a ON a.scope='role' AND b.key='role_emoji_'||a.subject
                  GROUP BY u.user_id,a.command HAVING bool_or(enabled) AND NOT bool_and(enabled)) t""")
    except Exception as exc:
        monitoring.add_error('점검',type(exc).__name__)
        latency=None
        alerts['DB 연결 또는 점검 실패']=1
    stats=monitoring.snapshot()
    if stats['errors']: alerts['서버 오류 (시작 이후)']=stats['errors']
    return dict(latency=latency,alerts={k:v for k,v in alerts.items() if v},logs=list(monitoring.logs),
                webhook=monitoring.webhook,**stats)

@router.get('/simulate')
async def simulate(uid:str,scope:Literal['role','user'],subject:str,key:str,value:Literal['true','false','default']):
    if key not in perm.command_catalog().values() or (scope=='user' and subject!=uid) or (scope=='role' and subject not in perm.ASSIGNABLE_ROLES):
        raise HTTPException(422,'대상 또는 명령어를 확인하세요.')
    async with db_connect() as db:
        name=await db.conn.fetchrow('SELECT display_name FROM users WHERE user_id=$1',uid)
        if not name: raise HTTPException(404,'사용자 없음')
        identity=perm.identity_for(uid,name[0],await perm.load_role_emojis(db),
            perm.parse_role_permissions(await reports.meta(db,'role_permissions')),settings.admin_user_ids)
        rows=await db.conn.fetch("SELECT * FROM command_access_rules WHERE (scope='user' AND subject=$1) OR (scope='role' AND subject=ANY($2::text[]))",uid,identity['roles'])
        projected=[r for r in rows if (r['scope'],r['subject'],r['command'])!=(scope,subject,key)]
        if value!='default':
            projected.append(dict(scope=scope,subject=subject,command=key,enabled=value=='true'))
        return perm.command_statuses(identity,projected,uid)[key]
