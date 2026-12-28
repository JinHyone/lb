import unittest
from unittest.mock import AsyncMock, patch
from linebot_app.command_registry import parse_command, allowed, build_help, search_target_number
from linebot_app.cooldowns import cooldown_command, DEFAULTS, format_remaining
from linebot_app.target_search import resolve_name


class CooldownSearchTests(unittest.IsolatedAsyncioTestCase):
    def test_remaining_time_labels(self):
        self.assertEqual(format_remaining(3600), "1시간")
        self.assertEqual(format_remaining(61), "1분 1초")
        self.assertEqual(format_remaining(600), "10분")
        self.assertEqual(format_remaining(0), "0초")

    def test_permissions_and_commands(self):
        self.assertFalse(allowed("nickname_generate"))
        self.assertFalse(allowed("cooldown_settings"))
        self.assertTrue(allowed("nickname_generate", admin=True))
        self.assertEqual(parse_command("/닉 남자 준 09 섭").name, "nickname_generate")
        self.assertEqual(parse_command("/통계 준이").name, "stats user")
        self.assertEqual(search_target_number("warnings", "/경고 조회 2"), 2)
        self.assertEqual(cooldown_command("/통계 나"), "통계 나")
        self.assertEqual(cooldown_command("/stats me"), "통계 나")
        self.assertEqual(cooldown_command("/통계 2"), "통계 대상")
        self.assertEqual(cooldown_command("/닉 남자 준 09 섭"), "닉")
        self.assertEqual(DEFAULTS["닉"], 0)
        self.assertEqual(DEFAULTS["내정보"], 3600)

    def test_help(self):
        self.assertIn("/도움말 조회", build_help("", admin=True))
        self.assertNotIn("/도움말 조회", build_help(""))
        self.assertIn("/내정보", build_help("", section="개인", cooldowns=DEFAULTS))
        self.assertIn("/유저", build_help("", admin=True, section="검색 유저"))

    async def test_ambiguous_names_require_selection(self):
        rows = [{"user_id":"1","display_name":"준이"}, {"user_id":"2","display_name":"준이"}]
        with patch("linebot_app.target_search.search_users", AsyncMock(return_value=rows)), patch(
            "linebot_app.target_search.remember_results", AsyncMock()
        ) as remember:
            selected, matches = await resolve_name("room", "caller", "준이")
            self.assertIsNone(selected)
            self.assertEqual(matches, rows)
            remember.assert_awaited_once()

    async def test_exact_name_preferred(self):
        rows = [{"user_id":"1","display_name":"준이"}, {"user_id":"2","display_name":"준이2"}]
        with patch("linebot_app.target_search.search_users", AsyncMock(return_value=rows)):
            selected, matches = await resolve_name("room", "caller", "준이")
            self.assertEqual(selected["user_id"], "1")
