import unittest
from linebot_app.commands import parse_command, normalize_command, analysis_period
from linebot_app.help_text import build_help
class NextTests(unittest.TestCase):
    def test_search(self):
        self.assertEqual(parse_command('/검색 지우').name,'user_search')
        self.assertIn('/검색',build_help('',admin=True,section='검색'))
        self.assertNotIn('/검색',build_help(''))
        self.assertNotIn('/경고',build_help('',section='경고'))
    def test_alias(self):
        self.assertEqual(analysis_period('/분석 지난 주'),'last')
        self.assertEqual(normalize_command('/설정 소통 확인'),'/소통설정')
        self.assertEqual(parse_command('/설정 본방 확인').name,'settings_overview')
