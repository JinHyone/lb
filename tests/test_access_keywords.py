import unittest
from datetime import datetime, timezone, timedelta
from linebot_app.command_registry import allowed, build_help, parse_command, resolve_execution
from linebot_app.permissions import effective_rules, parse_access_edit, command_catalog, fixed_command_catalog, PROTECTED
from linebot_app.keyword_reactions import image_type, session_alive


class AccessTests(unittest.TestCase):
    def test_nickname_can_be_delegated(self):
        self.assertEqual(command_catalog()["닉"], "nickname_generate")
        self.assertFalse(allowed("nickname_generate"))
        self.assertTrue(allowed("nickname_generate", access={"nickname_generate": True}))
        self.assertEqual(parse_access_edit("역할 인증자 닉 허용"),
                         ("역할 인증자", "닉", "nickname_generate", "허용"))

    def test_permission_management_cannot_be_delegated(self):
        self.assertIn("/권한설정", fixed_command_catalog())
        self.assertFalse(allowed("permission_settings", access={"permission_settings": True},
                                 granted=["permission_settings"]))
        self.assertTrue(allowed("permission_settings", permission_manager=True))
        with self.assertRaisesRegex(ValueError, "방장·부방장·admin 전용"):
            parse_access_edit("역할 인증자 권한설정 허용")

    def test_precedence(self):
        rows = [
            dict(scope="role", subject="인증자", command="warnings", enabled=True),
            dict(scope="role", subject="부방장", command="warnings", enabled=False),
            dict(scope="user", subject="U1", command="warnings", enabled=True),
            dict(scope="role", subject="인증자", command="permission_settings", enabled=True),
        ]
        role = effective_rules(rows, ["인증자", "부방장"], "U2")
        user = effective_rules(rows, ["인증자", "부방장"], "U1")
        self.assertFalse(allowed("warnings", access=role))
        self.assertTrue(allowed("warnings", access=user))
        self.assertFalse(allowed("permission_settings", access=user))
        self.assertTrue(allowed("permission_settings", admin=True))

    def test_personal_command_override_and_help(self):
        access = {"personal:/내정보": False, "keyword_settings": True}
        self.assertFalse(allowed("personal", text="/내정보", access=access))
        self.assertTrue(allowed("personal", text="/내순위", access=access))
        self.assertIsNotNone(resolve_execution("personal", text="/내정보", access=access)[1])
        help_text = build_help("", section="개인", access=access)
        self.assertNotIn("/내정보", help_text)
        self.assertIn("/내순위", help_text)
        self.assertIn("/키워드 설정", build_help("", section="키워드", access=access))

    def test_commands_and_edit_syntax(self):
        self.assertEqual(parse_command("/키워드 설정 안녕 2").name, "keyword_settings")
        self.assertEqual(parse_command("/키워드분석").name, "personal")
        self.assertEqual(parse_access_edit("개인 @이름 내정보 차단"),
                         ("개인 @이름", "내정보", "personal:/내정보", "차단"))
        self.assertEqual(parse_access_edit("역할 인증자 통계 나 허용")[-2:], ("stats me", "허용"))
        self.assertFalse(PROTECTED.intersection(command_catalog().values()))
        with self.assertRaises(ValueError):
            parse_access_edit("인증자 권한설정 허용")

    def test_keyword_session_and_images(self):
        now = datetime.now(timezone.utc)
        self.assertTrue(session_alive(now.isoformat()))
        self.assertFalse(session_alive((now-timedelta(minutes=16)).isoformat()))
        self.assertFalse(session_alive("invalid"))
        self.assertEqual(image_type(b"\xff\xd8\xffabc"), "image/jpeg")
        self.assertEqual(image_type(b"\x89PNG\r\n\x1a\nabc"), "image/png")
        self.assertIsNone(image_type(b"<svg>"))
