import unittest
from linebot_app.commands import parse_command
from linebot_app import flex_reports as f
class ReportsTest(unittest.TestCase):
    def test_commands(self):
        for command,expected in [('/유저 @a','user_report'),('/닉변 @a','nickname_report'),('/통계 시간대 30','activity_report'),('/주간보고 설정 켜기','weekly_report'),('/통계 나','stats me')]:
            self.assertEqual(parse_command(command).name,expected)
    def test_empty_activity(self):
        self.assertEqual(f.activity('방',7,[0]*8,[[0]*8 for _ in range(7)])['size'],'giga')
    def test_empty_history(self):
        self.assertEqual(f.history('이름',[])['type'],'bubble')
    def test_weekly_zero(self):
        self.assertEqual(f.weekly('방','기간',0,0,0,[(d,0) for d in '월화수목금토일'],[],0,0,0)['type'],'bubble')
