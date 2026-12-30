import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from linebot_app import unsend


class UnsendTests(unittest.IsolatedAsyncioTestCase):
    async def test_marks_message_and_invalidates_index(self):
        @asynccontextmanager
        async def transaction():
            yield
        conn = SimpleNamespace(transaction=transaction)
        db = SimpleNamespace(conn=conn, execute=AsyncMock(side_effect=[
            None, None, SimpleNamespace(fetchall=AsyncMock(return_value=[{'id': 4, 'event_id': 'e'}])),
            None, None, None]))
        @asynccontextmanager
        async def connect():
            yield db
        event = {'source': {'type': 'group', 'groupId': 'g'}, 'unsend': {'messageId': 'm'}, 'timestamp': 1000}
        with patch.object(unsend, 'db_connect', connect):
            await unsend.handle_unsend(event)
        calls = db.execute.await_args_list
        self.assertIn('pg_advisory_xact_lock', calls[0].args[0])
        self.assertEqual(calls[0].args[1], ('group:g', 'm'))
        self.assertIn('UPDATE messages SET unsent_at', calls[2].args[0])
        self.assertIn('DELETE FROM keyword_index_daily', calls[-1].args[0])
        self.assertIn('DELETE FROM keyword_index_done', calls[-1].args[0])
        self.assertIn('k.user_id=a.uid', calls[-1].args[0])
        self.assertEqual(calls[-1].args[1][1], [4])

    async def test_unknown_source_ignored(self):
        with patch.object(unsend, 'db_connect') as connect:
            await unsend.handle_unsend({'unsend': {'messageId': 'm'}})
        connect.assert_not_called()
