import unittest
from unittest.mock import AsyncMock, patch
from linebot_app.warning_options import parse_warning_options


class WarningOptionsTests(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(parse_warning_options("/경고 준이"), ("/경고 준이", 1, ""))
        self.assertEqual(parse_warning_options("/경고 준이 2 반복 도배"), ("/경고 준이", 2, "반복 도배"))
        self.assertEqual(parse_warning_options("/경고 취소 1 사유 오인 처리"), ("/경고 취소 1", 1, "오인 처리"))
        self.assertEqual(parse_warning_options("/경고 1 3"), ("/경고 1", 3, ""))

    def test_invalid(self):
        for text in ("/경고 준이 0", "/경고 준이 101", "/경고 준이 -1", "/경고 준이 | 2",
                     "/경고 준이 2 사유", "/경고 준이 사유 " + "가" * 501):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_warning_options(text)


class WarningOptionsDispatchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Dispatch tests exercise warning routing independently of cooldown storage.
        mocked = patch("linebot_app.cooldowns.cooldown_command", return_value=None)
        mocked.start()
        self.addCleanup(mocked.stop)

    async def test_options_preserved_for_name_and_number(self):
        from linebot_app import message_handler as h
        from linebot_app.command_registry import parse_command
        row = {"user_id": "target", "display_name": "준이", "last_seen": "2026-12-28"}
        handler = AsyncMock(return_value=h.CommandResult())
        def context(text):
            return h.CommandContext(api=None, event=None, source=None, source_type="group",
                raw_chat_id="room", chat_id="group:room", user_id="caller", stripped=text,
                targets=[], parsed=parse_command(text), sender_display_name=None, elevated_admin=False,
                command_permissions=["warnings"], role_permissions={}, owner_role=False,
                manager_role=False, reply_parts=[], claim=None)
        with patch.dict(h.COMMAND_HANDLERS, {"warnings": handler}), \
             patch("linebot_app.target_search.search_users", AsyncMock(return_value=[row])), \
             patch("linebot_app.services.selected_user", AsyncMock(return_value=row)):
            for text, base in [("/경고 준이 2 도배", "/경고 준이"),
                               ("/경고 취소 1 2 오인", "/경고 취소 1")]:
                await h.execute_command(context(text))
                ctx = handler.await_args.args[0]
                self.assertEqual(ctx.stripped, base)
                self.assertEqual(ctx.targets, ["target"])
                self.assertEqual(ctx.warning_amount, 2)
                self.assertTrue(ctx.warning_reason)

    async def test_cancel_sql_requires_full_amount(self):
        from types import SimpleNamespace
        from linebot_app.services import cancel_warnings, issue_warnings
        db = SimpleNamespace(conn=SimpleNamespace(fetch=AsyncMock(return_value=[])))
        await cancel_warnings(db, "room", "target", "admin", "now", 3, "오인")
        sql, *args = db.conn.fetch.await_args.args
        self.assertIn("COUNT(*) FROM candidates", sql)
        self.assertIn("FOR UPDATE", sql)
        self.assertEqual(args[-2:], [3, "오인"])
        await issue_warnings(db, "room", "target", "admin", "now", 2, "도배")
        self.assertIn("generate_series", db.conn.fetch.await_args.args[0])
