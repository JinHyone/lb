import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from linebot_app import account_status


class AccountStatusTests(unittest.IsolatedAsyncioTestCase):
    async def test_profile_results(self):
        conn = SimpleNamespace(execute=AsyncMock())
        @asynccontextmanager
        async def db():
            yield SimpleNamespace(conn=conn)
        class Missing(Exception):
            status = 404
        class Forbidden(Exception):
            status = 403
        api = SimpleNamespace(get_profile=AsyncMock(side_effect=[
            SimpleNamespace(display_name='이름'), Missing(), Forbidden()]))
        with patch.object(account_status, 'db_connect', db):
            self.assertEqual(await account_status.check_account(api, 'U1'), 'available')
            self.assertEqual(await account_status.check_account(api, 'U1'), 'unavailable')
            self.assertEqual(await account_status.check_account(api, 'U1'), 'unknown')
