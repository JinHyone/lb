import unittest

from linebot_app.line_utils import is_countable_message


class StatisticsFilterTests(unittest.TestCase):
    def test_short_reactions_are_excluded(self):
        for value in ("ㅋㅋ", "ㅋㅋㅋㅋ", "ㅎㅎ", "ㅇㅇ", "ㄴㄴ", "ㅇㅋ", "ㅠㅠ", "ㅜㅜ", "ㅇㅇ!!"):
            with self.subTest(value=value):
                self.assertFalse(is_countable_message("text", value))

    def test_meaningful_short_messages_are_counted(self):
        for value in ("응", "왜?", "맞아", "고마워", "ㄱㅅ"):
            with self.subTest(value=value):
                self.assertTrue(is_countable_message("text", value))

    def test_commands_empty_and_non_text_are_excluded(self):
        self.assertFalse(is_countable_message("text", "/통계"))
        self.assertFalse(is_countable_message("text", "   "))
        self.assertFalse(is_countable_message("sticker", "안녕"))




import unittest
from datetime import date, datetime, timedelta, timezone
from linebot_app.analysis_metrics import activity_streak, ranking_changes, retention
from linebot_app.command_registry import normalize_command
class MetricsTest(unittest.TestCase):
    def test_streak(self):
        d=date(2026,12,24)
        self.assertEqual(activity_streak([d-timedelta(days=1),d-timedelta(days=2)],d),2)
    def test_rank(self):
        a=({'user_id':'a'},None); b=({'user_id':'b'},None)
        self.assertEqual(ranking_changes([a,a,b],[b,b,a]),{'a':1,'b':-1})
    def test_retention(self):
        t=datetime(2026,12,1,tzinfo=timezone.utc)
        self.assertEqual(retention([('a',t),('b',t+timedelta(days=6))],[('a',t)],t+timedelta(days=7)),(1,1))
    def test_alias(self):
        self.assertEqual(normalize_command('/설정 본방 조회'),'/설정 본방 확인')
        self.assertEqual(normalize_command('/통계   나'),'/통계 나')


import unittest
from datetime import date,timedelta
from linebot_app.personal import required,progress,streaks,COMMANDS
from linebot_app.command_registry import parse_command
from linebot_app.command_registry import build_help
class PersonalTests(unittest.TestCase):
    def test_boundaries(self):
        self.assertEqual(required(1),15)
        self.assertEqual(progress(14),(1,14,15))
        self.assertEqual(progress(15),(2,0,required(2)))
        self.assertEqual(progress(sum(required(i) for i in range(1,100))+3),(100,3,required(100)))
    def test_streak(self):
        today=date(2026,12,24)
        self.assertEqual(streaks({today-timedelta(days=i):1 for i in (1,2,4)},today),(2,2))
    def test_public_help(self):
        for cmd in COMMANDS:
            self.assertEqual(parse_command(cmd).name,'personal')
            self.assertIn(cmd,build_help('',section='개인'))
