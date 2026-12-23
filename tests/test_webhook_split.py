"""Exercise the extracted orchestration with mocked boundaries (no LINE/PG required)."""
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1] / 'linebot_app'

def isolated(file, name, **namespace):
    tree = ast.parse((ROOT / file).read_text())
    node = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == name)
    node.decorator_list = []
    namespace.update(Request=object, HTTPException=HTTPException)
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(file), 'exec'), namespace)
    return namespace[name]

class WebhookSplitTests(unittest.IsolatedAsyncioTestCase):
    async def test_dispatch_and_order(self):
        class Message(NS): pass
        class InvalidSignatureError(Exception): pass
        events = [NS(type='memberJoined'), NS(type='join', source='g'), Message(type='message'), NS(type='memberLeft'), NS(type='other')]
        calls = []
        async def membership(e, api, kind): calls.append(kind)
        async def group(chat, api, force): calls.append(('join', chat, force))
        async def message(request, e, api): calls.append('message')
        fn = isolated('webhook.py', 'callback', parser=NS(parse=Mock(return_value=events)),
            InvalidSignatureError=InvalidSignatureError, log=Mock(), MessageEvent=Message,
            field=lambda e,k,default=None:getattr(e,k,default), source_identity=lambda s:(None,s,None),
            handle_membership=membership, group_name_for=group, handle_message=message)
        request=NS(headers={'X-Line-Signature':'sig'}, body=AsyncMock(return_value=b'{}'), app=NS(state=NS(line_api=object())))
        self.assertEqual(await fn(request), {'status':'ok'})
        self.assertEqual(calls, ['memberJoined', ('join','g',True), 'message','memberLeft'])
    async def test_missing_signature(self):
        parser=Mock()
        fn=isolated('webhook.py','callback',parser=parser)
        with self.assertRaises(HTTPException) as ctx:
            await fn(NS(headers={}))
        self.assertEqual(ctx.exception.status_code,400)
        parser.parse.assert_not_called()
    async def test_duplicate_message_stops_before_command(self):
        record=AsyncMock(return_value=None); execute=AsyncMock()
        fn=isolated('message_handler.py','handle_message', source_identity=lambda s:('u','g','group'),
            group_name_for=AsyncMock(), field=lambda obj,*keys,default=None:getattr(obj,keys[0],default),
            mention_targets=lambda m:([],0,False), record_event=record, execute_command=execute, log=Mock())
        await fn(None,NS(source=object(),message=NS(type='text',text='/레벨',id='m'),webhook_event_id='e'),None)
        record.assert_awaited_once()
        execute.assert_not_awaited()
