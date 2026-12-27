import unittest

from linebot_app.command_registry import parse_command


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

    def test_legacy_keyword_disabled(self):
        from linebot_app.command_registry import build_help, usage_for, DELEGATION_NAMES
        for command in ("/키워드", "/키워드 설정 안녕 3", "/키워드 목록", "/키워드 취소", "/키워드 삭제 안녕"):
            self.assertIsNone(parse_command(command).name)
            self.assertIsNone(usage_for(command, admin=True))
        for command in ("/키워드분석", "/키워드분석 7"):
            self.assertEqual(parse_command(command).name, "personal")
        for section in ("", "관리", "키워드"):
            help_text = build_help("", admin=True, section=section)
            self.assertNotRegex(help_text, r"/키워드(?:\s|$)")
        self.assertNotIn("키워드", DELEGATION_NAMES)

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




import unittest
from linebot_app.command_registry import REGISTRY, DELEGABLE, allowed, SECTIONS
from linebot_app.command_registry import parse_command
from linebot_app.command_registry import build_help

class RegistryTests(unittest.TestCase):
    def test_permission_matrix(self):
        for key, spec in REGISTRY.items():
            self.assertTrue(allowed(key, admin=True))
            self.assertEqual(allowed(key), spec.permission == 'public')
            self.assertEqual(allowed(key, granted=[key]), spec.permission != 'admin')
        self.assertFalse(allowed(None, admin=True))
    def test_aliases_and_hidden(self):
        for text in ('/멘션', '/mentions', '/데이터베이스', '/db'):
            self.assertTrue(REGISTRY[parse_command(text).name].hidden)
            self.assertNotIn(text, build_help('', admin=True))
        self.assertTrue(allowed(parse_command('/설정 소통').name, granted=['activity_settings']))
        self.assertFalse(allowed(parse_command('/설정 권한').name, granted=['permission_settings']))
    def test_help_entries_registered(self):
        for entries in SECTIONS.values():
            for key, _ in entries:
                self.assertIn(key, REGISTRY)
        self.assertIn('db', DELEGABLE)


import unittest
from linebot_app.command_registry import parse_command, analysis_period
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


import ast
import unittest
from pathlib import Path
from linebot_app.command_registry import REGISTRY, EXECUTION_ROUTES, allowed, resolve_execution

class ExecutionTests(unittest.TestCase):
    def test_all_registered_commands_have_routes(self):
        self.assertEqual(set(REGISTRY), set(EXECUTION_ROUTES))
        tree = ast.parse((Path(__file__).resolve().parents[1] / 'linebot_app' / 'message_handler.py').read_text())
        mapping = next(n.value for n in tree.body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'COMMAND_HANDLERS' for t in n.targets))
        routes = {k.value for k in mapping.keys}
        functions = {n.name for n in tree.body if isinstance(n, ast.AsyncFunctionDef)}
        self.assertEqual(len(mapping.keys), len(routes))
        self.assertTrue(all(v.id in functions for v in mapping.values))
        self.assertEqual(routes, set(EXECUTION_ROUTES.values()))
        self.assertFalse(any(isinstance(n, ast.Name) and n.id == 'command_authorized' for n in ast.walk(tree)))
    def test_execution_permission_matrix(self):
        for key in REGISTRY:
            for admin in (False, True):
                for granted in ((), (key,)):
                    with self.subTest(key=key, admin=admin, granted=granted):
                        route, denial = resolve_execution(key, admin=admin, granted=granted)
                        self.assertEqual(route is not None, allowed(key, admin=admin, granted=granted))
                        self.assertEqual(bool(denial), route is None)
    def test_unknown_and_denied(self):
        self.assertEqual(resolve_execution(None), (None, None))
        self.assertIsNone(resolve_execution('unknown', admin=True)[0])
        self.assertEqual(resolve_execution('stats user')[1], '사용 권한이 없어요.')


import unittest
from linebot_app.command_registry import build_help
from linebot_app.command_registry import parse_command, analysis_period, normalize_command

class HelpTests(unittest.TestCase):
    def test_permissions_and_hidden_commands(self):
        self.assertNotIn('/분석', build_help('기준'))
        self.assertIn('/경고', build_help('기준', granted=['warnings'], section='관리'))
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


import unittest
from linebot_app.command_registry import parse_command, normalize_command, analysis_period
from linebot_app.command_registry import build_help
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

class AutomaticUsageTests(unittest.TestCase):
    def test_numeric_and_unknown_commands_are_ignored(self):
        from linebot_app.command_registry import usage_for
        for text in ('/1', '/2', '/3', '/123', '/1 추가', '/7', '/없는명령', '/통'):
            for admin in (False, True):
                self.assertIsNone(parse_command(text).name)
                self.assertIsNone(usage_for(text, admin=admin, granted=DELEGABLE))

    def test_known_command_usage_and_explicit_help(self):
        from linebot_app.command_registry import usage_for
        self.assertIn('/통계', usage_for('/통계 잘못된인수', admin=True))
        self.assertIsNone(usage_for('/데이터베이스 잘못된인수', admin=True))
        self.assertEqual(parse_command('/도움말 분석').name, 'help')

class SearchTargetTests(unittest.TestCase):
    def test_target_slots(self):
        from linebot_app.command_registry import search_target_number
        for text in ('/유저 2','/닉변 2','/통계 2','/입퇴장 2','/경고 2','/경고 취소 2'):
            self.assertEqual(search_target_number(parse_command(text).name,text),2)
        for text in ('/통계 -2','/입퇴장 전체','/경고','/성장 2','/2','/유저 @이름'):
            self.assertIsNone(search_target_number(parse_command(text).name,text))
        self.assertEqual(search_target_number('warnings','/경고 999'),0)
