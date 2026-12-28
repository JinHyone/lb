import unittest
from unittest.mock import AsyncMock, patch
from linebot_app.command_registry import allowed, parse_command, search_target_number


class WarningSearchTests(unittest.TestCase):
    def test_delegated_search_permissions(self):
        self.assertTrue(allowed("user_search", granted=["warnings"]))
        self.assertTrue(allowed("search_select", granted=["warnings"]))
        self.assertFalse(allowed("warnings", granted=[]))
        self.assertFalse(allowed("user_search", granted=[]))

    def test_warning_number_forms(self):
        for cmd in ("/경고 2", "/경고 취소 2", "/경고 조회 2"):
            self.assertEqual(parse_command(cmd).name, "warnings")
            self.assertEqual(search_target_number("warnings", cmd), 2)


class WarningDispatchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Dispatch tests exercise warning routing independently of cooldown storage.
        mocked = patch("linebot_app.cooldowns.cooldown_command", return_value=None)
        mocked.start()
        self.addCleanup(mocked.stop)

    def context(self, text, targets=None):
        from linebot_app.message_handler import CommandContext
        return CommandContext(api=None, event=None, source=None, source_type="group",
            raw_chat_id="room", chat_id="group:room", user_id="caller", stripped=text,
            targets=targets or [], parsed=parse_command(text), sender_display_name=None,
            elevated_admin=False, command_permissions=["warnings"], role_permissions={},
            owner_role=False, manager_role=False, reply_parts=[], claim=None)

    async def test_name_tag_and_number_reach_handler(self):
        from linebot_app import message_handler as h
        from linebot_app.target_search import resolve_name
        row = {"user_id": "target", "display_name": "준이", "last_seen": "2026-12-28"}
        handler = AsyncMock(return_value=h.CommandResult())
        with patch.dict(h.COMMAND_HANDLERS, {"warnings": handler}), \
             patch("linebot_app.target_search.resolve_name", AsyncMock(return_value=(row, []))), \
             patch("linebot_app.services.selected_user", AsyncMock(return_value=row)):
            for text, targets in [("/경고 준이", []), ("/경고 취소 준이", []),
                                  ("/경고 조회 준이", []), ("/경고 취소 1", []),
                                  ("/경고 @준이", ["target"])]:
                await h.execute_command(self.context(text, targets))
                self.assertEqual(handler.await_args.args[0].targets, ["target"])

    async def test_unique_name_or_partial_reaches_handler(self):
        from linebot_app import message_handler as h
        row = {"user_id": "target", "display_name": "준이", "last_seen": "2026-12-28"}
        handler = AsyncMock(return_value=h.CommandResult())
        with patch.dict(h.COMMAND_HANDLERS, {"warnings": handler}), \
             patch("linebot_app.target_search.search_users", AsyncMock(return_value=[row])):
            for text in ("/경고 준이", "/경고 취소 준이", "/경고 취소 준"):
                await h.execute_command(self.context(text))
                self.assertEqual(handler.await_args.args[0].targets, ["target"])

    async def test_duplicate_names_require_number(self):
        from linebot_app import message_handler as h
        rows = [{"user_id": str(i), "display_name": "준이", "last_seen": "2026-12-28"}
                for i in (1, 2)]
        handler = AsyncMock()
        with patch.dict(h.COMMAND_HANDLERS, {"warnings": handler}), \
             patch("linebot_app.target_search.search_users", AsyncMock(return_value=rows)), \
             patch("linebot_app.target_search.remember_results", AsyncMock()) as remember:
            for text, example in (("/경고 준이", "/경고 1"),
                                  ("/경고 취소 준이", "/경고 취소 1")):
                ctx = self.context(text)
                await h.execute_command(ctx)
                handler.assert_not_awaited()
                self.assertIn(example, ctx.reply_parts[0])
                remember.assert_awaited()
            self.assertEqual(remember.await_count, 2)

    async def test_search_is_read_only(self):
        from linebot_app import message_handler as h
        row = {"user_id": "target", "display_name": "준이", "last_seen": "2026-12-28"}
        handler = AsyncMock()
        with patch.dict(h.COMMAND_HANDLERS, {"warnings": handler}), \
             patch("linebot_app.services.search_users", AsyncMock(return_value=[row])), \
             patch("linebot_app.services.remember_results", AsyncMock()) as remember:
            ctx = self.context("/경고 검색 준이")
            await h.execute_command(ctx)
            handler.assert_not_awaited()
            remember.assert_awaited_once()
            self.assertIn("준이", ctx.reply_parts[0])
