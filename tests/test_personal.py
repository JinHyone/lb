import unittest
from datetime import date,timedelta
from linebot_app.personal import required,progress,streaks,COMMANDS
from linebot_app.commands import parse_command
from linebot_app.help_text import build_help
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
            self.assertIn(cmd,build_help(''))
