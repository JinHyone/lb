import unittest
from linebot_app.command_registry import REGISTRY, EXECUTION_ROUTES, allowed, build_help, parse_command, resolve_execution
from linebot_app.permissions import (
    command_catalog, fixed_command_catalog, parse_access_edit, effective_rules, validate_role_emoji
)
from linebot_app.cooldowns import cooldown_command, COMMAND_COOLDOWNS, DEFAULTS


class PermissionAuditTests(unittest.TestCase):
    def test_every_registry_key_is_listed_or_expanded(self):
        catalog = set(command_catalog().values()) | set(fixed_command_catalog().values())
        self.assertEqual(set(REGISTRY) - catalog, {'personal'})

    def test_execution_and_cooldown_coverage(self):
        from linebot_app.message_handler import COMMAND_HANDLERS
        self.assertFalse(set(REGISTRY) - set(EXECUTION_ROUTES))
        self.assertFalse(set(EXECUTION_ROUTES.values()) - set(COMMAND_HANDLERS))
        exempt = {'personal', 'stats me', 'help', 'permission_settings', 'cooldown_settings'}
        self.assertFalse(set(REGISTRY) - set(COMMAND_COOLDOWNS) - exempt)

    def test_admin_default_and_explicit_grant(self):
        for key in ('nickname_generate', 'role_settings', 'main_room_settings', 'weekly_report', 'db'):
            with self.subTest(key=key):
                self.assertFalse(allowed(key))
                self.assertTrue(allowed(key, access={key: True}))
                self.assertIsNotNone(resolve_execution(key, access={key: True})[0])
        self.assertEqual(parse_access_edit('개인 U123 /닉 허용')[-2:], ('nickname_generate', '허용'))

    def test_permission_management_cannot_be_granted(self):
        for rules in ({'permission_settings': True}, {}):
            self.assertFalse(allowed('permission_settings', access=rules))
            self.assertTrue(allowed('permission_settings', permission_manager=True, access=rules))
            self.assertTrue(allowed('permission_settings', admin=True, access=rules))
        self.assertIn('설정 권한', build_help('', section='설정', permission_manager=True))
        self.assertNotIn('설정 권한', build_help('', section='설정'))
        rows = [{'scope':'user','subject':'u','command':'permission_settings','enabled':True}]
        self.assertNotIn('permission_settings', effective_rules(rows, [], 'u'))

    def test_role_emoji_cannot_escalate(self):
        emojis = {'방장':'👑', '관리자':'🔑', '부방장':'⭐', '인증자':'', '여자':''}
        for role in ('방장', '관리자', '부방장'):
            with self.assertRaises(ValueError):
                validate_role_emoji(role, '', emojis, admin=False)
        for emoji in ('👑', 'x👑', '⭐'):
            with self.assertRaises(ValueError):
                validate_role_emoji('인증자', emoji, emojis, admin=False)
        validate_role_emoji('인증자', '🌱', emojis, admin=False)
        validate_role_emoji('방장', '🌟', emojis, admin=True)

    def test_new_cooldowns_and_aliases(self):
        for command, expected in [('/닉 남자 준이 09 섭','닉'), ('/설정 본방','본방설정'),
                                  ('/통계 -7','통계 날짜'), ('/분석 시간대','분석 시간대')]:
            self.assertEqual(cooldown_command(command), expected)
            self.assertIn(expected, DEFAULTS)
        self.assertTrue(all(name in DEFAULTS for name in COMMAND_COOLDOWNS.values()))


class PermissionDispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_delegated_nickname_and_permission_gate(self):
        from contextlib import asynccontextmanager
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, patch
        from linebot_app import message_handler as handler

        @asynccontextmanager
        async def db():
            yield object()

        ctx = SimpleNamespace(
            parsed=parse_command('/닉 남자 준이 09 바닐라'), stripped='/닉 남자 준이 09 바닐라',
            elevated_admin=False, permission_manager=False, command_permissions=[],
            access_rules={'nickname_generate': True}, user_id='u', role_emojis={},
            reply_parts=[], claim=None,
        )
        with patch.object(handler, 'db_connect', db), patch('linebot_app.cooldowns.acquire', AsyncMock(return_value=(0, None))):
            await handler.execute_command(ctx)
        self.assertTrue(ctx.reply_parts[0].endswith('_𝓥'))
        ctx.parsed = parse_command('/권한설정 목록')
        ctx.stripped = '/권한설정 목록'
        ctx.access_rules = {'permission_settings': True}
        ctx.reply_parts = []
        await handler.execute_command(ctx)
        self.assertIn('권한', ctx.reply_parts[0])
