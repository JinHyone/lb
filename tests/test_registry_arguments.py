import unittest
from linebot_app.commands import parse_command, analysis_period
from linebot_app.command_registry import REGISTRY, COMPILED_RULES

class RegistryArgumentTests(unittest.TestCase):
    def test_rules_registered(self):
        for key, *_ in COMPILED_RULES:
            self.assertIn(key, REGISTRY)

    def test_legacy_forms(self):
        cases = {'/HELP':'help','/stats me':'stats me','/통계 @홍길동':'stats user','/분석 시간대 30':'activity_report','/분석 지난 주':'weekly_report','/설정 본방 확인':'settings_overview','/설정 주간보고 켜기':'weekly_report','/설정 관리자방 해제':'admin_report_room','/경고 @가\n나':'warnings','/없는명령':None}
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_command(text).name, expected)

    def test_arguments_and_periods(self):
        self.assertEqual(parse_command('/소통미달 -2').low_activity_offset, 2)
        self.assertEqual(parse_command('/설정 환영 문구 A\nB').welcome_settings_argument, '문구 A\nB')
        self.assertEqual(analysis_period('/주간보고'), 'last')
        self.assertEqual(analysis_period('/분석'), 'current')
        self.assertEqual(analysis_period('/분석 한 달'), 'month')
