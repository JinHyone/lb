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

    def test_main_room_settings_command(self):
        self.assertEqual(parse_command("/본방설정").name, "main_room_settings")
        command = parse_command("/본방설정 해제")
        self.assertEqual(command.name, "main_room_settings")
        self.assertEqual(command.main_room_settings_argument, "해제")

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

    def test_welcome_settings_multiline_message_is_preserved(self):
        message = "문구 {이름}님, 환영합니다!\n\n공지사항을 확인해 주세요.\n즐거운 소통 부탁드립니다!"
        command = parse_command("/환영설정 " + message)
        self.assertEqual(command.name, "welcome_settings")
        self.assertEqual(command.welcome_settings_argument, message)

    def test_welcome_settings_long_message_is_preserved(self):
        message = "문구 " + ("환영합니다! " * 399) + "환영합니다!"
        command = parse_command("/환영설정 " + message)
        self.assertEqual(command.name, "welcome_settings")
        self.assertEqual(command.welcome_settings_argument, message)


if __name__ == "__main__":
    unittest.main()
