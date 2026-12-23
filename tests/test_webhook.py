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
    namespace.update(Request=object, HTTPException=HTTPException, CommandContext=object, CommandResult=object)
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



class StabilityTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancel_warning_uses_atomic_update(self):
        row = {'id': 17}
        db = NS(execute=AsyncMock(return_value=NS(fetchone=AsyncMock(return_value=row))))
        fn = isolated('services.py', 'cancel_latest_warning')
        self.assertEqual(await fn(db,'g','u','admin','now'), row)
        sql, params = db.execute.call_args.args
        self.assertIn('FOR UPDATE', sql)
        self.assertIn('AND active=TRUE RETURNING id', sql)
        self.assertEqual(params, ('admin','now','g','u'))
        db.execute.return_value.fetchone.return_value = None
        self.assertIsNone(await fn(db,'g','u','admin','now'))

    async def test_invalid_signature_rejected(self):
        class InvalidSignatureError(Exception): pass
        parser=NS(parse=Mock(side_effect=InvalidSignatureError))
        fn=isolated('webhook.py','callback',parser=parser,InvalidSignatureError=InvalidSignatureError)
        with self.assertRaises(HTTPException) as ctx:
            await fn(NS(headers={'X-Line-Signature':'bad'},body=AsyncMock(return_value=b'{}')))
        self.assertEqual(ctx.exception.status_code,400)

class CommandDispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_dispatch_preserves_result_and_blocks_denied(self):
        from linebot_app.command_registry import resolve_execution
        handler = AsyncMock(return_value=(True, ('token', [1])))
        fn = isolated('message_handler.py', 'execute_command', resolve_execution=resolve_execution, COMMAND_HANDLERS={'warnings': handler})
        context = NS(parsed=NS(name='warnings'), stripped='/경고', elevated_admin=False, command_permissions=(), reply_parts=[], claim=None)
        self.assertEqual(await fn(context), (False, None))
        self.assertTrue(context.reply_parts)
        handler.assert_not_awaited()
        context.elevated_admin=True
        context.reply_parts=[]
        self.assertEqual(await fn(context), (True, ('token', [1])))
        handler.assert_awaited_once_with(context)

    async def test_main_room_handler_validation(self):
        setter = AsyncMock()
        fn = isolated('message_handler.py', '_command_main_room_settings', set_main_stats_room=setter)
        replies = []
        self.assertEqual(await fn(NS(source_type='user', chat_id='g', parsed=NS(main_room_settings_argument=''), reply_parts=replies, claim=None)), (False, None))
        setter.assert_not_awaited()
        await fn(NS(source_type='group', chat_id='g', parsed=NS(main_room_settings_argument=''), reply_parts=replies, claim=None))
        setter.assert_awaited_once_with('g')

    def test_context_contract(self):
        from dataclasses import dataclass, FrozenInstanceError
        from linebot_app.command_registry import ParsedCommand
        tree = ast.parse((ROOT / 'message_handler.py').read_text())
        node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'CommandContext')
        ns = dict(dataclass=dataclass, ParsedCommand=ParsedCommand)
        exec(compile(ast.Module(body=[node], type_ignores=[]), '<context>', 'exec'), ns)
        cls = ns['CommandContext']
        values = dict.fromkeys(cls.__dataclass_fields__)
        values.update(parsed=ParsedCommand('help'), reply_parts=[])
        first = cls(**values)
        second = cls(**dict(values, reply_parts=[]))
        first.reply_parts.append('test')
        self.assertEqual(second.reply_parts, [])
        with self.assertRaises(FrozenInstanceError):
            first.chat_id = 'other'
        handlers = [n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name.startswith('_command_')]
        self.assertEqual(len(handlers), 21)
        for handler in handlers:
            self.assertEqual([a.arg for a in handler.args.args], ['context'])
            self.assertIsNone(handler.args.kwarg)
