import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from fastapi import HTTPException

from linebot_app import chat_media, dashboard


class ImageTests(unittest.TestCase):
    def test_formats_and_limit(self):
        self.assertEqual(chat_media.image_content_type(b'\xff\xd8\xffabc'), 'image/jpeg')
        self.assertEqual(chat_media.image_content_type(b'\x89PNG\r\n\x1a\nabc'), 'image/png')
        self.assertIsNone(chat_media.image_content_type(b'<svg/>'))
        self.assertIsNone(chat_media.image_content_type(b'\xff\xd8\xff' + b'x' * chat_media.MAX_IMAGE_BYTES))


class HistoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_admin_required(self):
        request = SimpleNamespace(headers={})
        with patch.object(dashboard, 'settings', SimpleNamespace(admin_api_token='secret')):
            with self.assertRaises(HTTPException) as err:
                await dashboard.user_messages(request, 'user', None, 'all')
            self.assertEqual(err.exception.status_code, 403)
            with self.assertRaises(HTTPException):
                await dashboard.message_image(request, 1)

    async def test_page_cursor_and_scope(self):
        conn = SimpleNamespace(fetch=AsyncMock(return_value=[
            {'id': i, 'chat_id': 'room', 'message_type': 'text', 'message_text': 'hello',
             'created_at': '', 'media_status': None} for i in range(40, 9, -1)]))
        @asynccontextmanager
        async def db():
            yield SimpleNamespace(conn=conn)
        with patch.object(dashboard, 'authorize'), patch.object(dashboard, 'db_connect', db), \
             patch.object(dashboard, 'meta', AsyncMock(return_value='room')):
            result = await dashboard.user_messages(SimpleNamespace(), 'u', 50, 'main')
        self.assertEqual(len(result['messages']), 30)
        self.assertEqual(result['next_before'], '11')
        self.assertTrue(result['messages'][0]['is_main'])
        self.assertEqual(conn.fetch.await_args.args[1:], ('u', 50, 'room', False))

    async def test_deleted_filter(self):
        conn = SimpleNamespace(fetch=AsyncMock(return_value=[]))
        @asynccontextmanager
        async def db():
            yield SimpleNamespace(conn=conn)
        with patch.object(dashboard, 'authorize'), patch.object(dashboard, 'db_connect', db), \
             patch.object(dashboard, 'meta', AsyncMock(return_value=None)):
            await dashboard.user_messages(SimpleNamespace(), 'u', None, 'all', 'deleted')
        self.assertTrue(conn.fetch.await_args.args[-1])
        self.assertIn('m.unsent_at IS NOT NULL', conn.fetch.await_args.args[0])

    async def test_save_and_retry(self):
        conn = SimpleNamespace(execute=AsyncMock())
        @asynccontextmanager
        async def db():
            yield SimpleNamespace(conn=conn)
        row = {'message_id': 2, 'line_message_id': 'line', 'attempts': 1}
        blob = SimpleNamespace(get_message_content=AsyncMock(return_value=b'\xff\xd8\xffabc'))
        with patch.object(chat_media, 'db_connect', db):
            await chat_media.process_image(blob, row, 'token')
            self.assertIn("status='ready'", conn.execute.await_args.args[0])
            blob.get_message_content.side_effect = TimeoutError()
            await chat_media.process_image(blob, row, 'token')
            self.assertEqual(conn.execute.await_args.args[3], 'pending')
            row['attempts'] = chat_media.MAX_ATTEMPTS
            await chat_media.process_image(blob, row, 'token')
            self.assertEqual(conn.execute.await_args.args[3], 'failed')

class VideoTests(unittest.IsolatedAsyncioTestCase):
    def test_mp4_validation(self):
        self.assertEqual(chat_media.video_content_type(b'\x00\x00\x00\x18ftypmp42xxxx'), 'video/mp4')
        self.assertIsNone(chat_media.video_content_type(b'<html>error</html>'))

    async def test_video_save(self):
        conn = SimpleNamespace(execute=AsyncMock())
        @asynccontextmanager
        async def db():
            yield SimpleNamespace(conn=conn)
        blob = SimpleNamespace(get_message_content=AsyncMock(return_value=b'\x00\x00\x00\x18ftypmp42xxxx'))
        with patch.object(chat_media, 'db_connect', db):
            await chat_media.process_image(blob, dict(message_id=2, line_message_id='v', attempts=1, message_type='video'), 'token')
        self.assertEqual(conn.execute.await_args.args[3], 'video/mp4')

class ExpandedImageTests(unittest.TestCase):
    def test_signatures(self):
        cases = [
            (b'GIF89a123', 'image/gif'),
            (b'RIFF1234WEBPdata', 'image/webp'),
            (b'BM' + b'0' * 12, 'image/bmp'),
            (b'II*\x00data', 'image/tiff'),
            (bytearray(b'\x00\x00\x00\x18ftypmif1\x00\x00\x00\x00avifmif1'), 'image/avif'),
            (b'\x00\x00\x00\x10ftypheic\x00\x00\x00\x00', 'image/heic'),
            (b'\x00\x00\x00\x10ftypmif1\x00\x00\x00\x00', 'image/heif'),
        ]
        for data, mime in cases:
            with self.subTest(mime=mime):
                self.assertEqual(chat_media.image_content_type(data), mime)
        self.assertIsNone(chat_media.image_content_type(b'RIFF1234WAVEdata'))
        self.assertIsNone(chat_media.image_content_type(b'\x00\x00\x00\x80ftypavif'))
        self.assertEqual(chat_media.MAX_IMAGE_BYTES, 20 * 1024 * 1024)

    def test_limit_boundary(self):
        data = b'\xff\xd8\xff' + b'x' * (chat_media.MAX_IMAGE_BYTES - 3)
        self.assertEqual(chat_media.image_content_type(data), 'image/jpeg')
        self.assertIsNone(chat_media.image_content_type(data + b'x'))

class HistoryFilterTests(unittest.IsolatedAsyncioTestCase):
    async def test_filters_are_bound_and_dates_use_local_midnight(self):
        from datetime import date
        conn = SimpleNamespace(fetch=AsyncMock(return_value=[]))
        @asynccontextmanager
        async def db():
            yield SimpleNamespace(conn=conn)
        with patch.object(dashboard, 'authorize'), patch.object(dashboard, 'db_connect', db), \
             patch.object(dashboard, 'meta', AsyncMock(return_value='group:main')), \
             patch.object(dashboard, 'settings', SimpleNamespace(timezone='Asia/Seoul')):
            result = await dashboard.user_messages(SimpleNamespace(), 'U1', None, 'all', 'all',
                q="안녕' OR true", kind='text', room_id='group:one',
                start=date(2026, 12, 1), end=date(2026, 12, 2))
        sql, *args = conn.fetch.await_args.args
        self.assertNotIn("안녕' OR true", sql)
        self.assertEqual(args, ['U1', None, None, None, "안녕' OR true", 'text', 'group:one',
            '2026-11-30T15:00:00+00:00', '2026-12-02T15:00:00+00:00'])
        self.assertIn('m.created_at<$9', sql)
        self.assertEqual(result['messages'], [])

    async def test_invalid_date_range_and_room_authorization(self):
        from datetime import date
        with patch.object(dashboard, 'authorize'):
            with self.assertRaises(HTTPException) as error:
                await dashboard.user_messages(SimpleNamespace(), 'U1', None, 'all', 'normal',
                    start=date(2026, 12, 3), end=date(2026, 12, 2))
            self.assertEqual(error.exception.status_code, 422)
        with self.assertRaises(HTTPException):
            await dashboard.message_rooms(SimpleNamespace(headers={}), 'U1')

    async def test_room_names_and_main_flag(self):
        conn = SimpleNamespace(fetch=AsyncMock(return_value=[
            {'chat_id':'group:one','chat_name':'본방'}, {'chat_id':'room:two','chat_name':None}]))
        @asynccontextmanager
        async def db():
            yield SimpleNamespace(conn=conn)
        with patch.object(dashboard, 'authorize'), patch.object(dashboard, 'db_connect', db), \
             patch.object(dashboard, 'meta', AsyncMock(return_value='group:one')):
            result = await dashboard.message_rooms(SimpleNamespace(), 'U1')
        self.assertTrue(result['rooms'][0]['is_main'])
        self.assertFalse(result['rooms'][1]['is_main'])
