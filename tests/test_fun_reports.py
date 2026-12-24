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
