import unittest
from linebot_app.help_text import build_help
from linebot_app.commands import parse_command

class HelpTests(unittest.TestCase):
    def test_current_commands_and_scope(self):
        text = build_help('테스트 기준')
        self.assertNotIn('/멘션', text)
        self.assertNotIn('/데이터베이스', text)
        for command in ('/유저 @사용자', '/닉변 @사용자', '/분석 지난주', '/분석 이번주', '/분석 한달', '/분석 시간대 30', '/관리자방설정 확인', '/관리자방설정 해제', '/분석 설정 켜기', '/분석 설정 끄기'):
            self.assertIn(command, text)
            self.assertIsNotNone(parse_command(command).name)
        for removed in ('/통계 이번주', '/통계 한달', '/통계 시간대', '/주간보고'):
            self.assertNotIn(removed, text)
        self.assertIn('본방의 남아 있는 채팅 기록', text)
        self.assertIn('테스트 기준', text)
        self.assertLess(len(text), 4500)
