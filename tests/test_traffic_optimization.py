import asyncio
from collections import OrderedDict
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from linebot_app import chat_media, keyword_index


class TrafficOptimizationTests(unittest.IsolatedAsyncioTestCase):
    async def test_idle_media_waits_for_notification(self):
        claim = AsyncMock(return_value=None)
        with patch.object(chat_media, "claim_image", claim):
            task = asyncio.create_task(chat_media.image_storage_loop(None))
            try:
                await asyncio.sleep(0.02)
                self.assertEqual(claim.await_count, 1)
                await asyncio.sleep(0.02)
                self.assertEqual(claim.await_count, 1)
                chat_media.notify_media_available()
                await asyncio.sleep(0.02)
                self.assertEqual(claim.await_count, 2)
            finally:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task

    async def test_idle_keyword_index_waits_for_notification(self):
        index = AsyncMock(return_value=0)
        with patch.object(keyword_index, "index_batch", index), patch.object(keyword_index, "COALESCE_SECONDS", 0.005):
            task = asyncio.create_task(keyword_index.index_loop())
            try:
                await asyncio.sleep(0.02)
                self.assertEqual(index.await_count, 1)
                keyword_index.notify_index()
                await asyncio.sleep(0.02)
                self.assertEqual(index.await_count, 2)
            finally:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task

    async def test_media_is_stored_by_content_hash(self):
        from contextlib import asynccontextmanager
        import hashlib
        conn = SimpleNamespace(execute=AsyncMock())
        @asynccontextmanager
        async def db():
            yield SimpleNamespace(conn=conn)
        data = b"ID3sample-audio"
        blob = SimpleNamespace(get_message_content=AsyncMock(return_value=data))
        with patch.object(chat_media, "db_connect", db):
            await chat_media.process_image(blob, {
                "message_id": 1, "line_message_id": "x", "attempts": 1,
                "message_type": "audio"
            }, "token")
        sql, *args = conn.execute.await_args.args
        self.assertIn("ON CONFLICT(hash)", sql)
        self.assertEqual(args[4], hashlib.sha256(data).hexdigest())
        self.assertEqual(args[3], data)
        self.assertIsNone(args[5])

    async def test_report_cache_reuses_only_valid_tokens(self):
        from contextlib import asynccontextmanager
        from linebot_app import image_reports as reports
        db = SimpleNamespace(execute=AsyncMock())
        @asynccontextmanager
        async def connect():
            yield db
        with patch.object(reports, "_recent_reports", OrderedDict()):
            token = await reports.publish_report(b'png', connect)
            self.assertEqual(token, await reports.publish_report(b'png', connect))
            self.assertEqual(reports.report_bytes(token), b'png')
            self.assertEqual(db.execute.await_count, 1)
            with patch.object(reports.time, "time", return_value=10**12):
                self.assertIsNone(reports.report_bytes(token))

    async def test_large_duplicate_never_sends_bytes(self):
        from contextlib import asynccontextmanager
        conn = SimpleNamespace(execute=AsyncMock(return_value='UPDATE 1'))
        @asynccontextmanager
        async def db():
            yield SimpleNamespace(conn=conn)
        blob = SimpleNamespace(get_message_content=AsyncMock(return_value=b'ID3'+b'x'*8192))
        with patch.object(chat_media, 'db_connect', db):
            await chat_media.process_image(blob,dict(message_id=9,line_message_id='9',message_type='audio',attempts=1),'claim')
        self.assertEqual(conn.execute.await_count,1)
        self.assertFalse(any(isinstance(v,bytes) for v in conn.execute.await_args.args))

    def test_private_read_url_has_short_expiry(self):
        from linebot_app.object_store import PrivateStore
        from urllib.parse import urlsplit, parse_qs
        client = PrivateStore("0"*32,"test-bucket","example","only-for-test")
        url = urlsplit(client.url('line-chat/v1/test'))
        self.assertEqual(url.scheme, 'https')
        self.assertEqual(parse_qs(url.query)['X-Amz-Expires'],['300'])
        self.assertNotIn("only-for-test",url.query)
