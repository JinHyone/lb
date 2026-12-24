import unittest
from unittest.mock import patch
from linebot_app.fun_reports import keywords

class KeywordTests(unittest.TestCase):
    def test_dedup_and_commands(self):
        with patch('linebot_app.fun_reports.keyword_tokens', side_effect=lambda t:t.split()):
            self.assertEqual(keywords(['게임 게임','/게임','게임 선물']), [('게임',2),('선물',1)])

class RenderTests(unittest.TestCase):
    def test_png_reports(self):
        from linebot_app.render_engine import render_fun
        from PIL import Image
        import io
        for payload in [dict(title='오늘의 키워드',subtitle='예시',items=[('게임',5),('선물',2)],summary=[]),dict(title='오늘의 주인공',subtitle='예시',items=[('사용자',5)],summary=[]),dict(title='성장 그래프',subtitle='예시',summary=[('레벨','7')],points=[['2026-12-24',100,2],['2026-12-25',200,3]])]:
            im=Image.open(io.BytesIO(render_fun(payload)))
            self.assertEqual(im.format,'PNG'); im.verify()

class FinalizeTests(unittest.IsolatedAsyncioTestCase):
    async def test_finalize_transaction(self):
        from contextlib import asynccontextmanager
        from unittest.mock import AsyncMock, Mock
        from datetime import date
        from types import SimpleNamespace
        from linebot_app.fun_reports import finalize_mvp
        @asynccontextmanager
        async def transaction(): yield
        conn=SimpleNamespace(execute=AsyncMock(),transaction=transaction)
        @asynccontextmanager
        async def connect(): yield SimpleNamespace(conn=conn)
        with patch('linebot_app.fun_reports.db_connect',connect):
            await finalize_mvp(date(2026,12,25))
        self.assertEqual(conn.execute.await_count,2)
        sql,day=conn.execute.await_args.args
        self.assertIn('ON CONFLICT DO NOTHING',sql)
        self.assertIn('activity_date < $1',sql)
        self.assertEqual(day,date(2026,12,25))

class KeywordQualityTests(unittest.TestCase):
    def test_suffix_and_privacy(self):
        from linebot_app.fun_reports import keyword_analysis
        with patch('linebot_app.fun_reports._kiwi',return_value=None):
            result=keyword_analysis([('a','크리스마스에는 크리스마스에 https://example.com/비밀'),('b','크리스마스인데'),('c','/키워드분석')])
        self.assertEqual(result['items'],[('크리스마스',2)])
        self.assertEqual(result['keyword_details']['크리스마스']['users'],2)
    def test_shared_topic(self):
        from linebot_app.fun_reports import keyword_analysis
        with patch('linebot_app.fun_reports.keyword_tokens',side_effect=lambda t:t.split()):
            result=keyword_analysis([('a','게임')]*100+[(str(i),'크리스마스') for i in range(20)])
        self.assertEqual(result['items'][0],('크리스마스',20))

class KeywordSettingsTests(unittest.TestCase):
    def test_rising_and_excluded(self):
        from linebot_app.fun_reports import keyword_analysis
        with patch('linebot_app.fun_reports._kiwi',return_value=None):
            result=keyword_analysis([('a','크리스마스 게임'),('b','크리스마스'),('c','크리스마스')],[('a','게임')],('게임',))
        self.assertEqual(result['items'],[('크리스마스',3)])
        self.assertEqual(result['rising'],[['크리스마스',None,3]])
    def test_dictionary_fallback(self):
        from linebot_app.fun_reports import keyword_analysis
        with patch('linebot_app.fun_reports._kiwi',return_value=None):
            result=keyword_analysis([('a','네버랜드에서')],dictionary=('네버랜드',))
        self.assertIn(('네버랜드',1),result['items'])

class KeywordCommandIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_public_dispatch_and_failure(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        from linebot_app.command_registry import parse_command, normalize_command
        from linebot_app.message_handler import execute_command
        for command in ('/키워드분석','/키워드분석 어제','/키워드분석  7','/키워드분석 30'):
            command=normalize_command(command)
            ctx=SimpleNamespace(parsed=parse_command(command),stripped=command,elevated_admin=False,command_permissions=[],claim=None,reply_parts=[],user_id='u',sender_display_name='name',api=None)
            with patch('linebot_app.fun_reports.report',AsyncMock(return_value={'title':'test'})), patch('linebot_app.image_reports.message',AsyncMock(return_value='image')):
                self.assertEqual((await execute_command(ctx)).messages,('image',))
            with patch('linebot_app.fun_reports.report',AsyncMock(side_effect=RuntimeError('test'))):
                with self.assertLogs('linebot',level='ERROR'):
                    await execute_command(ctx)
                self.assertIn('오류',ctx.reply_parts[-1])

class IncrementalKeywordTests(unittest.TestCase):
    def test_batch_matches_direct(self):
        from linebot_app.keyword_index import tokenize_batch
        from linebot_app.fun_reports import keyword_analysis, rank_keywords
        from collections import Counter
        records=[('a','게임 게임'),('b','게임 선물'),('a','/키워드분석')]
        with patch('linebot_app.fun_reports._kiwi',return_value=None):
            done, counts=tokenize_batch([(i,u,t,'2026-12-24T10:00:00+00:00') for i,(u,t) in enumerate(records)],{'excluded':[],'dictionary':[]})
            expected=keyword_analysis(records)
        self.assertEqual(len(done),3)
        totals=Counter(); users={}
        for (_,u,w),n in counts.items():
            totals[w]+=n; users.setdefault(w,set()).add(u)
        total=totals.pop(''); participants=len(users.pop(''))
        self.assertEqual(rank_keywords(totals,{w:len(u) for w,u in users.items()},Counter(),total,0,participants),expected)
