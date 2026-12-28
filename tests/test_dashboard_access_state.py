import unittest
from linebot_app.permissions import identity_for, command_statuses, parse_role_permissions


class DashboardAccessStateTests(unittest.TestCase):
    def identity(self, name="🌱 사용자", uid="U1", grants=None):
        return identity_for(uid, name, {"인증자": "🌱", "부방장": "⭐", "방장": "👑"},
                            grants or {}, {"ADMIN"})

    def test_roles_and_admin_match_bot_identity(self):
        self.assertEqual(self.identity("🌱⭐")["roles"], ["인증자", "부방장"])
        self.assertTrue(self.identity("🌱⭐")["permission_manager"])
        self.assertFalse(self.identity("🌱⭐")["admin"])
        self.assertTrue(self.identity("이름", "ADMIN")["admin"])
        self.assertTrue(self.identity("👑")["admin"])
        self.assertEqual(parse_role_permissions("invalid"), {})

    def test_effective_permissions_and_sources(self):
        identity = self.identity()
        role = dict(scope="role", subject="인증자", command="warnings", enabled=True)
        user = dict(scope="user", subject="U1", command="warnings", enabled=False)
        self.assertEqual(command_statuses(identity, [role], "U1")["warnings"],
                         {"allowed": True, "source": "직급 설정"})
        self.assertEqual(command_statuses(identity, [role, user], "U1")["warnings"],
                         {"allowed": False, "source": "개인 설정"})
        self.assertTrue(command_statuses(self.identity("👑"), [user], "U1")["warnings"]["allowed"])
        self.assertTrue(command_statuses(identity, [], "U1")["personal:/내정보"]["allowed"])
        self.assertFalse(command_statuses(identity, [], "U1")["nickname_generate"]["allowed"])

    def test_personal_command_override(self):
        row = dict(scope="user", subject="U1", command="personal:/내정보", enabled=False)
        result = command_statuses(self.identity(), [row], "U1")
        self.assertEqual(result["personal:/내정보"], {"allowed": False, "source": "개인 설정"})
        self.assertTrue(result["personal:/내순위"]["allowed"])
