import unittest
from linebot_app.command_registry import REGISTRY, DELEGABLE, allowed, SECTIONS
from linebot_app.commands import parse_command
from linebot_app.help_text import build_help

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
