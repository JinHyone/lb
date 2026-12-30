"""Exercise an isolated PostgreSQL database. No LINE or cloud credentials needed."""
import asyncio
from datetime import timedelta
import os
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from urllib.parse import urlsplit, urlunsplit
import uuid
import asyncpg


async def check():
    from linebot_app import database as db, services as s, reports as r, keyword_index as k
    from linebot_app import chat_media as media, dashboard, object_store, unsend
    from linebot_app.line_utils import iso_now, utc_now
    from linebot_app.message_handler import handle_message
    from linebot_app.keyword_reactions import consume_setup, reaction_items

    await db.initialize_database()
    room = 'group:test'
    await s.set_main_stats_room(room)

    async def record(i, uid='A', text='여행 이야기', kind='text', **kwargs):
        return await s.record_event('e'+str(i),uid,room,kind,text,kwargs.pop('targets',[]),
                                    kwargs.pop('unresolved',0),str(i),**kwargs)

    async def cancel(i):
        await unsend.handle_unsend({'source': {'type':'group','groupId':'test'},
            'unsend': {'messageId':str(i)},'timestamp':1000})

    async def ingest_media(i, payload):
        await record(i, text=None, kind='audio')
        row, token = await media.claim_image()
        await media.process_image(SimpleNamespace(get_message_content=AsyncMock(return_value=payload)),row,token)
        return row['message_id']

    try:
        results = await asyncio.gather(*(record(1) for _ in range(8)))
        assert sum(bool(v) for v in results)==1
        await cancel(2)
        assert await record(2) is None
        assert await s.record_event('e1','A',room,'text','dup',[],0,'3') is None
        assert await record(3,'B')
        await record(4,'C','ㅋㅋ')
        await record(5,'A','제주도 여행',targets=['B'],quoted_message_id='3',all_mentioned=True,unresolved=1)
        async with db.db_connect() as d:
            c = d.conn
            assert await c.fetchval('select count(*) from mentions')==3
            assert await c.fetchval('select sum(total_count) from user_message_stats')==3
            await c.execute("UPDATE users SET display_name=user_id,display_name_updated_at=$1",iso_now())
            await c.execute("INSERT INTO keyword_setup_sessions VALUES($1,'B','인사',1,$2)",room,iso_now())
            assert (await record(6,'B','안녕하세요'))['setup_pending']
            await consume_setup(None,{'type':'text','text':'안녕하세요'},room,'B',permitted=True)
            assert (await reaction_items(d,'인사'))[0]['text_content']=='안녕하세요'
        assert (await record(7,'B','인사'))['has_keyword']
        await k.index_batch()
        await cancel(5)
        async with db.db_connect() as d:
            assert await d.conn.fetchval("select count(*) from keyword_index_done")==4
            assert await d.conn.fetchval('select count(*) from mentions')==0
            assert await d.conn.fetchval("select count(*) from keyword_index_state")==1
        await k.index_batch()
        assert not (await k.query_report(room,r.today(),r.today()))['index_pending']
        async with db.db_connect() as d:
            c=d.conn
            await c.execute("UPDATE messages SET report_countable=NULL WHERE line_message_id IN ('4','6')")
            assert (await r.buckets(d,room))[0].total()==5
            await c.execute("INSERT INTO membership_events(chat_id,user_id,event_type,occurred_at) VALUES($1,'A','joined',$2)",
                            room, (utc_now()-timedelta(days=9)).isoformat())
            await c.execute("INSERT INTO messages(user_id,chat_id,message_type,message_text,created_at) VALUES('A',$1,'text','과거',$2)",
                            room,(utc_now()-timedelta(days=8)).isoformat())
            assert await r.cohort_retention(d,room,r.today()-timedelta(days=11),r.today(),utc_now())==(1,1)
        summary = await r.weekly(room,'테스트','current',member_ids=['B'])
        assert summary['args'][2]==5 and summary['args'][6]==[('B',3)],summary
        await r.profile(room,'A','A')
        await r.activity(room,'테스트',7)
        event = SimpleNamespace(source={'type':'group','groupId':'test','userId':'B'},
                                message={'type':'text','id':'8','text':'좋은 하루'},webhook_event_id='e8')
        api = SimpleNamespace(get_group_summary=AsyncMock(return_value={'groupName':'테스트'}))
        await handle_message(None,event,api)
        async with db.db_connect() as d:
            assert await d.conn.fetchval("SELECT count(*) FROM messages WHERE line_message_id='8'")==1

        request = SimpleNamespace(headers={'X-Admin-Token':'test'})
        payload = b'ID3'+b'a'*10000
        first = await ingest_media(9,payload)
        second = await ingest_media(10,payload)
        assert (await dashboard.message_image(request,second)).body==payload
        async with db.db_connect() as d:
            assert await d.conn.fetchval('SELECT count(*) FROM media_assets')==1
            await d.conn.execute("DELETE FROM messages WHERE id=$1",first)
        await s.cleanup_old_data()
        assert (await dashboard.message_image(request,second)).body==payload

        from scripts.optimize_existing import classify, migrate
        assert await classify(10)==3
        assert await classify(10)==0
        async with db.db_connect() as d:
            assert (await r.buckets(d,room))[0].total()==7
        class FakeStore:
            id='test/store'
            data={}
            def put(self,key,data,mime): self.data[key]=data
            def url(self,key,*,download=False): return 'https://example.invalid/'+key
            def read(self,key): return self.data[key]
            def remove(self,key): self.data.pop(key,None)

        client = FakeStore()
        with patch.object(object_store,'store',return_value=client), patch.dict(os.environ,MEDIA_STORAGE='r2',R2_ACCOUNT_ID='test'):
            with patch.object(client,'read',return_value=b'corrupt'):
                try:
                    await migrate(1)
                except ValueError:
                    pass
                else:
                    raise AssertionError("unverified migration succeeded")
            assert (await dashboard.message_image(request,second)).body==payload
            assert await migrate(1)==1
            assert (await dashboard.message_image(request,second)).body==payload
            remote = await ingest_media(11,payload+b'2')
            assert (await dashboard.message_image(request,remote,True))['url'].startswith('https://example.invalid/')
            assert (await dashboard.message_image(request,remote)).body==payload+b'2'
            with patch.object(client,'put',side_effect=OSError()):
                fallback = await ingest_media(12,payload+b'3')
            assert (await dashboard.message_image(request,fallback)).body==payload+b'3'
            async with db.db_connect() as d:
                await d.conn.execute("DELETE FROM messages WHERE id=$1",remote)
                await d.conn.execute("UPDATE media_objects SET created_at=now()-interval '2 days'")
            await s.cleanup_old_data()
            assert list(client.data.values())==[payload]
        async with db.db_connect() as d:
            await d.conn.execute("""INSERT INTO messages(user_id,chat_id,message_type,message_text,created_at,report_countable)
                SELECT 'u'||(i%20),'bench','text',repeat('채팅',50),$1,true FROM generate_series(1,10000)i""",iso_now())
            counts,_ = await r.buckets(d,'bench')
            assert counts.total()==10000 and len(counts)==20
            print('10,000 valid messages ->',len(counts),'daily rows. PostgreSQL integration passed.')
    finally:
        await db.close_pool()


async def isolated():
    url = os.environ['TEST_DATABASE_URL']
    name = 'traffic_test_'+uuid.uuid4().hex
    conn = await asyncpg.connect(url)
    try:
        await conn.execute(f'CREATE DATABASE "{name}"')
        try:
            parts = urlsplit(url)
            env = dict(os.environ, DATABASE_URL=urlunsplit(parts._replace(path='/'+name)),
                       ADMIN_API_TOKEN='test', MENTION_NOTIFICATIONS_ENABLED='true', MEDIA_STORAGE='postgres',
                       R2_ACCOUNT_ID='', RETENTION_DAYS='180', MEDIA_RETENTION_DAYS='0')
            proc = await asyncio.create_subprocess_exec(sys.executable,__file__,'--child',env=env)
            if await proc.wait():
                raise SystemExit(1)
        finally:
            await conn.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
    finally:
        await conn.close()


if __name__=='__main__':
    asyncio.run(check() if '--child' in sys.argv and urlsplit(os.getenv('DATABASE_URL','')).path.startswith('/traffic_test_') else isolated())
