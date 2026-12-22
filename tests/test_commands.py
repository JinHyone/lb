import unittest

from linebot_app.commands import parse_command


class CommandParsingTests(unittest.TestCase):
    def test_korean_and_english_help_aliases(self):
        self.assertEqual(parse_command("/도움말").name, "help")
        self.assertEqual(parse_command("/도움말").name, "help")
        self.assertEqual(parse_command("/help").name, "help")

    def test_stats_day_offset(self):
        command = parse_command("/통계 -3")
        self.assertEqual(command.name, "stats day")
        self.assertEqual(command.stats_day_offset, 3)

    def test_stats_user_mention_command(self):
        self.assertEqual(parse_command("/통계 @홍길동").name, "stats user")
        self.assertEqual(parse_command("/통계 나").name, "stats me")
        self.assertEqual(parse_command("/통계 전체").name, "stats all")

    def test_membership_argument_is_still_recognized(self):
        self.assertEqual(parse_command("/입퇴장 전체").name, "membership")

    def test_role_settings_argument_is_preserved(self):
        command = parse_command("/역할설정 방장 👑")
        self.assertEqual(command.name, "role_settings")
        self.assertEqual(command.role_settings_argument, "방장 👑")

    def test_permission_settings_argument_is_preserved(self):
        command = parse_command("/권한설정 부방장 경고 허용")
        self.assertEqual(command.name, "permission_settings")
        self.assertEqual(command.permission_settings_argument, "부방장 경고 허용")

    def test_keyword_argument_is_preserved(self):
        command = parse_command("/키워드 설정 안녕 3")
        self.assertEqual(command.name, "keyword_settings")
        self.assertEqual(command.keyword_settings_argument, "설정 안녕 3")

    def test_welcome_settings_argument_is_preserved(self):
        command = parse_command("/환영설정 문구 {이름}님, 환영합니다!")
        self.assertEqual(command.name, "welcome_settings")
        self.assertEqual(command.welcome_settings_argument, "문구 {이름}님, 환영합니다!")


if __name__ == "__main__":
    unittest.main()
