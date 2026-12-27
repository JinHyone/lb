import unittest
from unittest.mock import patch
from linebot_app.fun_reports import keyword_terms
from linebot_app.keyword_filters import extract_name_calls
from linebot_app.keyword_index import tokenize_batch


class KeywordNameTests(unittest.TestCase):
    def test_calls_and_normal_words(self):
        with patch('linebot_app.fun_reports._kiwi', return_value=None):
            words = keyword_terms("준이야 게임 철수야 영화 땡땡'아' emoji 사과 바다",
                                  names=("준이", "철수", "땡땡"))
        self.assertTrue({"준이", "철수", "땡땡", "게임", "영화", "사과", "바다"} <= words)
        self.assertNotIn("emoji", words)
        self.assertNotIn("준이야", words)

    def test_unregistered_and_non_calls_untouched(self):
        text = "사과 바다 철수야구 준이야기"
        self.assertEqual(extract_name_calls(text, ("철수", "준이")), (text, set()))

    def test_suffixes_and_exclusions(self):
        with patch('linebot_app.fun_reports._kiwi', return_value=None):
            self.assertEqual(keyword_terms("민수님 민수야", names=("민수",)), {"민수"})
            self.assertNotIn("민수", keyword_terms("민수야", excluded=("민수",), names=("민수",)))

    def test_incremental_uses_names(self):
        with patch('linebot_app.fun_reports._kiwi', return_value=None):
            _, counts = tokenize_batch([(1,"u","준이야 게임","2026-12-24T10:00:00+00:00")],
                {"excluded":[], "dictionary":[], "names":["준이"]})
        self.assertTrue(any(word == "준이" for _,_,word in counts))


    def test_standalone_name_survives_tokenizer_omission(self):
        with patch('linebot_app.fun_reports.keyword_tokens', return_value=[]):
            self.assertIn('준이', keyword_terms('준이 게임', names=('준이',)))
