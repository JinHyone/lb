import unittest
from linebot_app.help_text import build_help
from linebot_app.commands import parse_command, analysis_period, normalize_command

class HelpTests(unittest.TestCase):
    def test_permissions_and_hidden_commands(self):
        self.assertNotIn('/분석', build_help('기준'))
        self.assertIn('/경고', build_help('기준', granted=['warnings']))
        self.assertNotIn('/설정', build_help('기준', granted=['warnings']))
        for section in ('통계','분석','관리','설정',''):
            text=build_help('기준', admin=True, section=section)
            self.assertNotIn('/멘션',text)
            self.assertNotIn('/데이터베이스',text)
            self.assertLess(len(text),4500)
    def test_aliases(self):
        for new,old in [('/설정 본방','/본방설정'),('/설정 관리자방 해제','/관리자방설정 해제'),('/설정 주간보고 켜기','/분석 설정 켜기'),('/설정 환영 문구 안녕\n친구','/환영설정 문구 안녕\n친구')]:
            self.assertEqual(parse_command(new),parse_command(old))
        self.assertEqual(parse_command('/도움말 분석').name,'help')
        self.assertEqual(parse_command('/설정').name,'settings_overview')
        self.assertEqual(normalize_command('/분석   이번주'),'/분석 이번주')
    def test_period(self):
        self.assertEqual(analysis_period('/분석'),'current')
        self.assertEqual(analysis_period('/분석 지난주'),'last')
        self.assertEqual(analysis_period('/주간보고'),'last')
        self.assertEqual(analysis_period('/분석 한달'),'month')
