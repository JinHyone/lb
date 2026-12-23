import unittest
from linebot_app.command_registry import parse_command
from linebot_app import image_reports as f
class ReportsTest(unittest.TestCase):
    def test_commands(self):
        for command,expected in [('/유저 @a','user_report'),('/닉변 @a','nickname_report'),('/분석 시간대 30','activity_report'),('/주간보고 설정 켜기','weekly_report'),('/분석','weekly_report'),('/분석 지난주','weekly_report'),('/분석 이번주','weekly_report'),('/분석 한 달','weekly_report'),('/분석 설정 켜기','weekly_report'),('/분석 설정 끄기','weekly_report'),('/통계 나','stats me')]:
            self.assertEqual(parse_command(command).name,expected)
    def test_removed_stats_aliases(self):
        for command in ('/통계 이번주', '/통계 한달', '/통계 한 달', '/통계 시간대', '/통계 시간대 30'):
            self.assertIsNone(parse_command(command).name)
        for command in ('/분석 시간대', '/분석 시간대 90'):
            self.assertEqual(parse_command(command).name, 'activity_report')
    def test_empty_activity(self):
        self.assertEqual(f.fallback_activity('방',7,[0]*8,[[0]*8 for _ in range(7)])['size'],'giga')
    def test_empty_history(self):
        self.assertEqual(f.fallback_history('이름',[])['type'],'bubble')
    def test_weekly_zero(self):
        self.assertEqual(f.fallback_weekly('방','기간',0,0,0,[(d,0) for d in '월화수목금토일'],[],0,0,0)['type'],'bubble')


from linebot_app.image_reports import render,payload
from PIL import Image
from io import BytesIO
from linebot_app.render_engine import font

class RenderSmokeTests(unittest.TestCase):
    def test_all_png_layouts(self):
        try:
            font(24)
        except OSError:
            self.skipTest("Korean report font unavailable")
        p=dict(today='2026-12-24',name='테스트 😀 𝑨',level=2,xp=3,need=99,total=18,rank=1,ranks=[(1,3),(1,8),(1,18)],active=5,current=2,best=3,days={'2026-12-24':3},nearby=[dict(mine=True,rank=1,name='테스트',total_count=18)],threshold=10,communication_count=4,seconds=3600,peak=5,peak_week=10,months=[('2026-12',18)],milestones=[])
        fixtures=[payload('personal',c,p) for c in ['/내정보','/내순위','/내소통','/내기록']]+[payload('weekly','방','기간',10,5,2,[(d, i) for i,d in enumerate('월화수목금토일')],[('테스트',10)],1,0,0),payload('activity','방',7,[0]*8,[[0]*8 for _ in range(7)],hourly=[[i for i in range(24)] for _ in range(7)]),payload('history','이름',[]),payload('profile','이름',[(str(i),i) for i in range(7)],[(d,i) for i,d in enumerate('월화수목금토일')])]
        for fixture in fixtures:
            with self.subTest(kind=fixture["kind"]):
                with Image.open(BytesIO(render(fixture))) as image:
                    self.assertEqual(image.format, "PNG")
                    self.assertGreaterEqual(image.width, 1000)
                    image.load()
