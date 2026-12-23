import unittest

from linebot_app.stats_filter import is_countable_message


class StatisticsFilterTests(unittest.TestCase):
    def test_short_reactions_are_excluded(self):
        for value in ("ㅋㅋ", "ㅋㅋㅋㅋ", "ㅎㅎ", "ㅇㅇ", "ㄴㄴ", "ㅇㅋ", "ㅠㅠ", "ㅜㅜ", "ㅇㅇ!!"):
            with self.subTest(value=value):
                self.assertFalse(is_countable_message("text", value))

    def test_meaningful_short_messages_are_counted(self):
        for value in ("응", "왜?", "맞아", "고마워", "ㄱㅅ"):
            with self.subTest(value=value):
                self.assertTrue(is_countable_message("text", value))

    def test_commands_empty_and_non_text_are_excluded(self):
        self.assertFalse(is_countable_message("text", "/통계"))
        self.assertFalse(is_countable_message("text", "   "))
        self.assertFalse(is_countable_message("sticker", "안녕"))


if __name__ == "__main__":
    unittest.main()
