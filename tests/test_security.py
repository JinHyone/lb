import unittest
from linebot_app.permissions import token_matches

class TokenTests(unittest.TestCase):
    def test_empty(self):
        self.assertFalse(token_matches('', ''))
        self.assertFalse(token_matches(None, 'secret'))
    def test_unicode(self):
        self.assertFalse(token_matches('secret', 'é'))
        self.assertTrue(token_matches('비밀', '비밀'))
    def test_exact(self):
        self.assertTrue(token_matches('secret', 'secret'))
        self.assertFalse(token_matches('secret', 'secret '))
