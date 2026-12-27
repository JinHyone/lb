import unittest
from linebot_app.command_registry import HELP_TOPICS, build_help, parse_command


class HelpTopicTests(unittest.TestCase):
    def test_warning_examples_and_limits(self):
        text = build_help("", section="경고", granted=["warnings"])
        for example in ("/경고 준이 | 2 | 반복 도배", "/경고 취소 준이 | 2 | 오인 처리",
                        "/경고 조회 준이", "/경고 검색 준이"):
            self.assertIn(example, text)
            self.assertEqual(parse_command(example).name, "warnings")
        self.assertIn("1~100", text)
        self.assertIn("500자", text)

    def test_topic_permissions_match_execution(self):
        for name, (key, _) in HELP_TOPICS.items():
            with self.subTest(topic=name):
                self.assertNotIn(f"/도움말 {name} ·", build_help(""))
                self.assertIn(f"{name} 도움말", build_help("", admin=True, section=name))
                self.assertNotIn(f"{name} 도움말", build_help("", section=name))

    def test_warning_role_sees_search_but_not_admin_nickname(self):
        index = build_help("", granted=["warnings"])
        self.assertIn("/도움말 경고", index)
        self.assertIn("/도움말 검색", index)
        self.assertNotIn("/도움말 닉", index)
        self.assertIn("/닉 남자 준이 09 바닐라", build_help("", admin=True, section="/닉"))

    def test_help_search_finds_warning_options(self):
        self.assertIn("개수·사유", build_help("", admin=True, section="검색 경고"))
