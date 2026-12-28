import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
from linebot_app.keyword_reactions import GLOBAL_KEYWORD_CHAT, reaction_items, list_reactions


class GlobalKeywordTests(unittest.IsolatedAsyncioTestCase):
    async def test_lookup_uses_global_scope_and_legacy_fallback(self):
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(
            fetchall=AsyncMock(return_value=[{"item_type": "text", "text_content": "안녕"}]))))
        result = await reaction_items(db, "인사")
        sql, params = db.execute.await_args.args
        self.assertEqual(params, ("인사", "인사", GLOBAL_KEYWORD_CHAT))
        self.assertIn("ORDER BY (chat_id=?) DESC, updated_at DESC", sql)
        self.assertNotIn("chat_id=? AND keyword=?", sql)
        self.assertEqual(result[0]["text_content"], "안녕")

    async def test_list_deduplicates_across_rooms(self):
        db = SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(fetchall=AsyncMock(return_value=[]))))
        await list_reactions(db)
        sql, params = db.execute.await_args.args
        self.assertIn("DISTINCT ON (keyword)", sql)
        self.assertEqual(params, (GLOBAL_KEYWORD_CHAT,))
