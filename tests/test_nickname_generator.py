import unittest
from linebot_app.nickname_generator import generate_nickname
from linebot_app.command_registry import parse_command, build_help


class NicknameTests(unittest.TestCase):
    def test_example_and_configured_roles(self):
        self.assertEqual(generate_nickname("남자 준이 09 바닐라", {}), "🎢준이⁰⁹_𝓥")
        self.assertEqual(generate_nickname("여자 유나 01 돔", {"여자":"📡"}), "📡유나⁰¹_𝓓")
        self.assertEqual(generate_nickname("남성 민 99 섭", {"남자노미클":"🔭"}), "🔭민⁹⁹_𝓢")

    def test_styles_distinct(self):
        results = {generate_nickname(f"남자 준 09 {s}", {}) for s in ("돔","스위치","섭","바닐라")}
        self.assertEqual(len(results), 4)

    def test_invalid(self):
        for value in ("", "남자 준", "기타 준 09 돔", "남자 준 9 돔", "남자 준 09 기타", "남자 준_이 09 섭"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                generate_nickname(value, {})

    def test_admin_help(self):
        for command in ("/닉", "/닉 남자 준이 09 바닐라"):
            self.assertEqual(parse_command(command).name, "nickname_generate")
        self.assertIn("/닉", build_help("", admin=True, section="설정"))
        self.assertNotIn("/닉 ", build_help("", section="설정"))
        self.assertIsNone(parse_command("/닉기").name)
