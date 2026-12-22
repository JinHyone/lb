import unittest
from types import SimpleNamespace

from linebot_app.line_utils import field, mention_targets, source_identity


class LineUtilsTests(unittest.TestCase):
    def test_field_supports_dict_and_object(self):
        self.assertEqual(field({"userId": "U1"}, "user_id", "userId"), "U1")
        self.assertEqual(field(SimpleNamespace(user_id="U2"), "user_id"), "U2")

    def test_group_source_identity(self):
        user_id, chat_id, source_type = source_identity(
            SimpleNamespace(type="group", user_id="U1", group_id="G1")
        )
        self.assertEqual((user_id, chat_id, source_type), ("U1", "group:G1", "group"))

    def test_mention_targets_without_mention(self):
        self.assertEqual(mention_targets(SimpleNamespace( text="hello")), ([], 0, False))


if __name__ == "__main__":
    unittest.main()
