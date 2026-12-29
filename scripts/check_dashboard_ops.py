"""Run against a PostgreSQL server with CREATE DATABASE permission.

Set TEST_DATABASE_URL to an administrative connection URL. A uniquely named
throwaway database is created and dropped after the test.
"""
import os, sys, uuid
from urllib.parse import urlsplit, urlunsplit
import asyncio, base64, json
from fastapi import FastAPI
import httpx
from linebot_app import database
from linebot_app.dashboard_ops import router
from types import SimpleNamespace

async def main():
    await database.initialize_database()
    try:
        async with database.db_connect() as db:
            await db.execute("INSERT INTO users(user_id,first_seen,last_seen,display_name) VALUES(?,?,?,?)",('U1','2026-12-01','2026-12-01','테스트'))
            await db.execute("INSERT INTO membership_events(chat_id,user_id,event_type,occurred_at,chat_name) VALUES(?,?,?,?,?)",('group:G','U1','joined','2026-12-01T00:00:00+00:00','테스트방'))
        from linebot_app.console import router as console
        app=FastAPI(); app.include_router(console); app.include_router(router)
        class Line:
            async def get_group_members_ids(self, raw): return SimpleNamespace(member_ids=['U1'],next=None)
            async def get_group_member_profile(self, raw, uid): return SimpleNamespace(display_name='⭐ 새 이름')
        app.state.line_api=Line()
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test',headers={'X-Admin-Token':'test'}) as client:
            async def get(path):
                r=await client.get('/api/dashboard/ops/'+path); assert r.status_code==200,(path,r.status_code,r.text); return r.json()
            async def post(path,data):
                r=await client.post('/api/dashboard/ops/'+path,json=data); assert r.status_code==200,(path,r.status_code,r.text); return r.json()
            assert (await client.get('/api/dashboard/ops/config',headers={'X-Admin-Token':'bad'})).status_code==403
            assert (await client.post('/api/dashboard/ops/replies',headers={'X-Admin-Token':'bad'},content=b'{}')).status_code==403
            assert (await client.post('/api/dashboard/ops/rooms',json=dict(kind='main',value='group:unknown'))).status_code==422
            assert (await client.post('/api/dashboard/ops/activity',json=dict(male_min=1,female_min=1,male_emojis=['X'],female_emojis=['X']))).status_code==422
            assert (await get('config'))['rooms'][0]['id']=='group:G'
            await post('rooms',dict(kind='main',value='group:G'))
            await post('rooms',dict(kind='admin',value='group:G'))
            await post('rooms',dict(kind='weekly',value=True))
            await post('welcome',dict(room='group:G',enabled=True,message='{이름} 환영'))
            await post('activity',dict(male_min=90,female_min=70,male_emojis=['🎢'],female_emojis=['👩']))
            await post('role',dict(role='남자노미클',emoji='🎢'))
            await post('role',dict(role='인증자',emoji='🌱'))
            async with database.db_connect() as db:
                await db.execute("UPDATE users SET display_name=? WHERE user_id=?", ('🌱 테스트','U1'))
            initial=await get('access-state?user_id=U1')
            assert initial['roles']==['인증자'] and not initial['commands']['warnings']['allowed']
            await post('access',dict(scope='role',subject='인증자',command='warnings',enabled=True))
            assert (await get('access-state?user_id=U1'))['commands']['warnings']==dict(allowed=True,source='직급 설정')
            await post('access',dict(scope='user',subject='U1',command='warnings',enabled=False))
            assert (await get('access-state?user_id=U1'))['commands']['warnings']==dict(allowed=False,source='개인 설정')
            await post('access-state/refresh?user_id=U1',{})
            assert (await get('access-state?user_id=U1'))['user']['display_name']=='⭐ 새 이름'
            c=await get('config'); assert c['weekly'] and c['activity']['male_min']==90
            await post('access',dict(scope='user',subject='U1',command=c['commands']['닉'],enabled=True))
            assert (await get('access?scope=user&subject=U1'))[c['commands']['닉']] is True
            await post('cooldown',dict(command='내정보',minutes=30))
            assert (await get('config'))['cooldowns']['내정보']==1800
            assert (await post('nickname',dict(arguments='남자 준이 09 바닐라')))['nickname']=='🎢준이⁰⁹_𝓥'
            await post('replies',dict(keyword='안녕',items=[dict(type='text',text='반가워요'),dict(type='sticker',package='1',sticker='2')]))
            assert len((await get('replies'))[0]['items'])==2
            await post('replies',dict(keyword='사진',items=[dict(type='image',image=base64.b64encode(b'\x89PNG\r\n\x1a\nabc').decode())]))
            key=(await get('replies'))[0 if (await get('replies'))[0]['keyword']=='사진' else 1]['items'][0]['media_key']
            await post('replies',dict(keyword='사진',items=[dict(type='image',media_key=key)]))
            await post('replies/delete',dict(keyword='안녕'))
            for kind in ['stats','weekly','activity','low','warnings','alerts','membership','mentions']:
                result=await get('report?kind='+kind); assert result['kind']==kind
            assert len(await get('audit'))>=8
            r=await client.post('/api/dashboard/ops/export'); assert r.status_code==200 and 'users' in json.loads(r.content)['tables']
            base='/api/dashboard/console/'
            async def call(path,data=None,status=200):
                r=await client.request('POST' if data is not None else 'GET',base+path,json=data)
                assert r.status_code==status,(path,r.text)
                return r.json()
            for path in ['people','timeline','insights','health?deep=true','backups']:
                res=await call(path)
                if path.startswith('health'): assert res['latency'] is not None,res
            sim=await call('simulate?uid=U1&scope=user&subject=U1&key=warnings&value=true')
            assert sim['allowed'] and sim['source']=='개인 설정'
            saved=await call('backups?label=test',{})
            for action,value in [('memo','note'),('important','표시'),('access','차단')]:
                data=dict(ids=['U1'],action=action,value=value,command='nickname_generate')
                preview=await call('batch',data)
                await call('batch',dict(data,preview=False,expected=preview))
                await call('batch',dict(data,preview=False,expected=preview),409)
            for kind in ['정보 수정','권한']:
                row=(await call('timeline?kind='+kind))[0]
                await call('undo/'+row['undo'],{})
            await call('backups?label=test&restore='+str(saved['id']),{})
            assert len(await get('replies'))==1
            print('PostgreSQL dashboard integration passed')
    finally: await database.close_pool()


async def run_isolated():
    import asyncpg
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        raise SystemExit("TEST_DATABASE_URL is required")
    name = "dashboard_test_" + uuid.uuid4().hex
    parts = urlsplit(url)
    child_url = urlunsplit((parts.scheme, parts.netloc, "/" + name, parts.query, ""))
    conn = await asyncpg.connect(url)
    created = False
    try:
        await conn.execute(f'CREATE DATABASE "{name}"')
        created = True
        env = dict(os.environ, DATABASE_URL=child_url, ADMIN_API_TOKEN="test", PUBLIC_BASE_URL="https://example.com")
        proc = await asyncio.create_subprocess_exec(sys.executable, __file__, "--child", env=env)
        code = await proc.wait()
        if code:
            raise SystemExit(code)
    finally:
        if created:
            await conn.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
        await conn.close()

if __name__ == "__main__":
    asyncio.run(main() if "--child" in sys.argv else run_isolated())
