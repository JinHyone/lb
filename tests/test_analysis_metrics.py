import unittest
from datetime import date, datetime, timedelta, timezone
from linebot_app.analysis_metrics import activity_streak, ranking_changes, retention
from linebot_app.commands import normalize_command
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
