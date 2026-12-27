import unittest
from unittest.mock import patch
from linebot_app.fun_reports import keyword_terms
from linebot_app.line_utils import is_countable_message


class ContextFilterTests(unittest.TestCase):
    def test_reactions_and_generic_answers(self):
        with patch('linebot_app.fun_reports._kiwi', return_value=None):
            for text in ("대답 좀 해봐", "미친 대박 그래", "답변 했어", "emoji ㅋㅋ"):
                self.assertEqual(keyword_terms(text), set(), text)

    def test_topic_phrases_and_names(self):
        with patch('linebot_app.fun_reports._kiwi', return_value=None):
            words = keyword_terms("준이야 대답 속도 게임", names=("준이",))
            self.assertTrue({"준이", "대답 속도", "게임"} <= words)
            self.assertNotIn("대답", words)
            self.assertEqual(keyword_terms("대답 속도", excluded=("대답",)), {"속도"})

    def test_stats_unchanged(self):
        for text in ("대답", "미친", "안녕하세요"):
            self.assertTrue(is_countable_message("text", text))
        self.assertFalse(is_countable_message("text", "ㅋㅋ"))
