"""Exercise the extracted orchestration with mocked boundaries (no LINE/PG required)."""
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock
from fastapi import HTTPException
from dataclasses import dataclass

ROOT = Path(__file__).resolve().parents[1] / 'linebot_app'

def result_class():
    tree = ast.parse((ROOT / 'message_handler.py').read_text())
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'CommandResult')
    ns = dict(dataclass=dataclass)
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<result>', 'exec'), ns)
    return ns['CommandResult']

CommandResult = result_class()

def isolated(file, name, **namespace):
    tree = ast.parse((ROOT / file).read_text())
    node = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == name)
    node.decorator_list = []
    namespace.update(Request=object, HTTPException=HTTPException, CommandContext=object, CommandResult=CommandResult)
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
        handler = AsyncMock(return_value=CommandResult(claim=('token', [1]), messages=('image',)))
        fn = isolated('message_handler.py', 'execute_command', resolve_execution=resolve_execution, COMMAND_HANDLERS={'warnings': handler})
        context = NS(parsed=NS(name='warnings'), stripped='/경고', targets=[], elevated_admin=False, command_permissions=(), reply_parts=[], claim=None)
        self.assertEqual(await fn(context), CommandResult())
        self.assertTrue(context.reply_parts)
        handler.assert_not_awaited()
        context.elevated_admin=True
        context.reply_parts=[]
        self.assertEqual(await fn(context), CommandResult(claim=('token', [1]), messages=('image',)))
        handler.assert_awaited_once_with(context)

    async def test_main_room_handler_validation(self):
        setter = AsyncMock()
        fn = isolated('message_handler.py', '_command_main_room_settings', set_main_stats_room=setter)
        replies = []
        self.assertEqual(await fn(NS(source_type='user', chat_id='g', parsed=NS(main_room_settings_argument=''), reply_parts=replies, claim=None)), CommandResult())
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
        self.assertEqual(len(handlers), 24)
        for handler in handlers:
            self.assertEqual([a.arg for a in handler.args.args], ['context'])
            self.assertIsNone(handler.args.kwarg)


class ResponseTests(unittest.IsolatedAsyncioTestCase):
    async def test_send_and_claim(self):
        api = NS(reply_message=AsyncMock())
        finish = AsyncMock()
        fn = isolated('message_handler.py', 'send_response', TextMessage=NS,
                      ReplyMessageRequest=NS, MAX_REPLY_CHARS=8, finish_claim=finish, log=Mock())
        await fn(api, NS(reply_token='r'), text_parts=['abc', 'defgh'], claim=('t',[1]))
        self.assertEqual(api.reply_message.call_args.args[0].messages[0].text, 'abc\n\ndef')
        finish.assert_awaited_once_with([1], 't', delivered=True)
        api.reply_message.reset_mock(); finish.reset_mock()
        await fn(api, NS(reply_token='r'), ['image', 'sticker'])
        self.assertEqual(api.reply_message.call_args.args[0].messages, ['image','sticker'])
        finish.assert_not_awaited()
        api.reply_message.reset_mock()
        await fn(api, NS(reply_token='r'))
        api.reply_message.assert_not_awaited()

    async def test_failed_reply_releases_claim(self):
        api = NS(reply_message=AsyncMock(side_effect=RuntimeError('failed')))
        finish = AsyncMock()
        fn = isolated('message_handler.py', 'send_response', ReplyMessageRequest=NS,
                      finish_claim=finish, log=Mock())
        await fn(api, NS(reply_token='r'), ['image'], claim=('t',[1]), suppress_errors=True)
        finish.assert_awaited_once_with([1], 't', delivered=False)
        with self.assertRaises(RuntimeError):
            await fn(api, NS(reply_token='r'), ['image'])
        with self.assertRaises(ValueError):
            await fn(api, NS(reply_token='r'), ['image']*6)

    def test_command_handlers_do_not_send_directly(self):
        tree = ast.parse((ROOT / 'message_handler.py').read_text())
        for node in tree.body:
            if isinstance(node, ast.AsyncFunctionDef) and node.name != 'send_response':
                self.assertFalse(any(isinstance(n, ast.Attribute) and n.attr == 'reply_message' for n in ast.walk(node)), node.name)

class MainRoomLowActivityTests(unittest.IsolatedAsyncioTestCase):
    async def test_main_room_scope(self):
        from contextlib import asynccontextmanager
        @asynccontextmanager
        async def db_connect():
            yield object()
        for main in ('group:MAIN', 'room:MAIN', None):
            with self.subTest(main=main):
                lookup = AsyncMock(return_value=('2026-12-24', [{'user_id':'departed','day_count':0},{'user_id':'U1','day_count':2}]))
                profile = AsyncMock(return_value='테스트')
                fn = isolated('message_handler.py', '_command_low_activity', db_connect=db_connect,
                    reports=NS(meta=AsyncMock(return_value=main)), low_activity_users=lookup, current_member_ids=AsyncMock(return_value=["U1"]),
                    display_name_for=profile, read_activity=AsyncMock(return_value={'male_min':10,'female_min':5}), classify=lambda name,config:('남성',10),
                    MALE_GROUP_EMOJIS=['M'], FEMALE_GROUP_EMOJIS=['F'],
                    MALE_DAILY_MIN_MESSAGES=10, FEMALE_DAILY_MIN_MESSAGES=5)
                ctx=NS(api=object(), chat_id='group:ADMIN', parsed=NS(low_activity_offset=1), reply_parts=[], claim=None)
                await fn(ctx)
                if main:
                    lookup.assert_awaited_once_with(main,1,["U1"])
                    profile.assert_awaited_once_with(main.split(':')[0], 'MAIN', 'U1', ctx.api)
                    self.assertIn('본방',ctx.reply_parts[0])
                    self.assertIn('2개 / 10개',ctx.reply_parts[0])
                    self.assertNotIn('0개 / 10개',ctx.reply_parts[0])
                else:
                    lookup.assert_not_awaited()
                    profile.assert_not_awaited()
                    self.assertIn('/설정 본방',ctx.reply_parts[0])

class MemberListingTests(unittest.IsolatedAsyncioTestCase):
    async def test_pages_and_failure(self):
        fn = isolated('services.py', 'current_member_ids', field=field,
                      retry_read=lambda call: call(), logging=__import__('logging'))
        api = NS(get_group_members_ids=AsyncMock(side_effect=[NS(member_ids=['U1'], next='p'), NS(member_ids=['U2'], next=None)]))
        self.assertEqual(await fn('group:G', api), ['U1','U2'])
        api.get_group_members_ids.assert_awaited_with('G', start='p')
        self.assertIsNone(await fn('room:R', api))
        api.get_group_members_ids = AsyncMock(return_value=NS(member_ids=[], next=None))
        self.assertEqual(await fn('group:G', api), [])

class VerifiedActivityMemberTests(unittest.IsolatedAsyncioTestCase):
    async def test_departed_profile_never_uses_cache(self):
        class Missing(Exception):
            status = 404
        fn = isolated('message_handler.py', 'verified_member_name', field=field,
                      retry_read=lambda call: call())
        api = NS(get_group_member_profile=AsyncMock(side_effect=[Missing(), NS(display_name='새 멤버')]))
        self.assertIsNone(await fn('group','G','U1',api))
        self.assertEqual(await fn('group','G','U2',api), '새 멤버')

    async def test_zero_chat_and_departed(self):
        from contextlib import asynccontextmanager
        @asynccontextmanager
        async def db_connect():
            yield object()
        fn = isolated('message_handler.py', '_command_low_activity', db_connect=db_connect,
            reports=NS(meta=AsyncMock(return_value='group:G')),
            low_activity_users=AsyncMock(return_value=('2026-12-24',[{'user_id':'left','day_count':0},{'user_id':'new','day_count':0}])),
            current_member_ids=AsyncMock(return_value=None),
            verified_member_name=AsyncMock(side_effect=[None,'새 멤버']),
            display_name_for=AsyncMock(side_effect=AssertionError('cache used')),
            read_activity=AsyncMock(return_value={'male_min':10,'female_min':5}),
            classify=lambda name,config: ('남성',10) if name else None,
            MALE_GROUP_EMOJIS=['M'], FEMALE_GROUP_EMOJIS=['F'], MALE_DAILY_MIN_MESSAGES=10, FEMALE_DAILY_MIN_MESSAGES=5)
        for offset in (0, 1, 7):
            with self.subTest(offset=offset):
                fn.__globals__['verified_member_name'].side_effect = [None, '새 멤버']
                ctx=NS(api=object(), parsed=NS(low_activity_offset=offset), reply_parts=[], claim=None)
                await fn(ctx)
                self.assertIn('새 멤버 — 0개 / 10개',ctx.reply_parts[0])
                self.assertNotIn('left',ctx.reply_parts[0])
                self.assertNotIn('입퇴장',ctx.reply_parts[0])

class RankingAggregateRegression(unittest.IsolatedAsyncioTestCase):
    async def test_forbidden_listing_is_not_repeated(self):
        class Forbidden(Exception):
            status = 403
        logger = Mock()
        fn = isolated('services.py', 'current_member_ids', field=field,
                      retry_read=lambda call: call(), logging=logger)
        api = NS(get_group_members_ids=AsyncMock(side_effect=Forbidden()))
        self.assertIsNone(await fn('group:G', api))
        self.assertIsNone(await fn('group:G', api))
        api.get_group_members_ids.assert_awaited_once()
        logger.getLogger.assert_not_called()

    async def test_aggregate_does_not_filter_members(self):
        from contextlib import asynccontextmanager
        from datetime import datetime, timedelta
        from zoneinfo import ZoneInfo
        db = NS(execute=AsyncMock(side_effect=[NS(fetchone=AsyncMock(return_value={'total':1000,'day_count':1000,'users':3})), NS(fetchall=AsyncMock(return_value=[{'user_id':'A','count':500},{'user_id':'B','count':300}]))]))
        @asynccontextmanager
        async def connect():
            yield db
        fn = isolated('services.py','statistics',datetime=datetime,timedelta=timedelta,ZoneInfo=ZoneInfo,settings=NS(timezone='Asia/Seoul'),db_connect=connect)
        result=await fn(member_ids=['A','B'])
        self.assertEqual(result['total'],1000)
        self.assertEqual(result['day_count'],1000)
        self.assertEqual(result['users'],3)
        self.assertNotIn('ANY',db.execute.await_args_list[0].args[0])
        self.assertIn('ANY',db.execute.await_args_list[1].args[0])
        self.assertEqual([r['user_id'] for r in result['top']],['A','B'])


class MainRoomWarningsTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_warning_actions_use_main_room(self):
        import re
        from contextlib import asynccontextmanager
        for command in ('/경고','/경고 @대상','/경고 1','/경고 취소 @대상','/경고 취소 1','/경고주의'):
            for main in ('group:MAIN','room:MAIN',None):
                with self.subTest(command=command,main=main):
                    db=NS(execute=AsyncMock(return_value=NS(fetchall=AsyncMock(return_value=[{'target_id':'U1','n':3}]))),commit=AsyncMock())
                    @asynccontextmanager
                    async def connect():
                        yield db
                    meta=AsyncMock(return_value=main)
                    name=AsyncMock(return_value='대상')
                    count=AsyncMock(return_value=3)
                    cancel=AsyncMock(return_value={'id':1})
                    fn=isolated('message_handler.py','_command_warning_alerts' if command=='/경고주의' else '_command_warnings',
                        db_connect=connect,reports=NS(meta=meta),display_name_for=name,warning_count=count,
                        cancel_latest_warning=cancel,iso_now=lambda:'now',re=re,WARNING_ALERT_THRESHOLD=3)
                    ctx=NS(api=object(),chat_id='group:ADMIN',user_id='admin',stripped=command,targets=['U1'],reply_parts=[],claim=None,warning_amount=1,warning_reason='')
                    await fn(ctx)
                    meta.assert_awaited_once_with(db,'main_stats_room')
                    if main is None:
                        db.execute.assert_not_awaited()
                        cancel.assert_not_awaited()
                        count.assert_not_awaited()
                        name.assert_not_awaited()
                        self.assertIn('/설정 본방',ctx.reply_parts[0])
                        continue
                    name.assert_awaited_once_with(main.split(':')[0],'MAIN','U1',ctx.api)
                    if '취소' in command:
                        cancel.assert_awaited_once_with(db,main,'U1','admin','now')
                        count.assert_awaited_once_with(main,'U1')
                    else:
                        sql,params=db.execute.call_args.args
                        self.assertEqual(params[0],main)
                        if command not in ('/경고','/경고주의'):
                            self.assertIn('INSERT INTO moderation_warnings',sql)
                            count.assert_awaited_once_with(main,'U1')
                        else:
                            self.assertIn('active=TRUE',sql)
                            self.assertIn('본방',ctx.reply_parts[0])

class LowActivityMembershipSQLTests(unittest.IsolatedAsyncioTestCase):
    async def test_current_membership_filter_for_every_date(self):
        from contextlib import asynccontextmanager
        from datetime import datetime,timedelta,timezone
        from zoneinfo import ZoneInfo
        db=NS(execute=AsyncMock(return_value=NS(fetchall=AsyncMock(return_value=[]))))
        @asynccontextmanager
        async def connect():
            yield db
        fn=isolated('services.py','low_activity_users',datetime=datetime,timedelta=timedelta,timezone=timezone,
                    ZoneInfo=ZoneInfo,settings=NS(timezone='Asia/Seoul'),db_connect=connect)
        for offset in (0,1,7):
            for ids in (None,[],['U1']):
                with self.subTest(offset=offset,ids=ids):
                    await fn('group:MAIN',offset,ids)
                    sql,params=db.execute.call_args.args
                    self.assertEqual(sql.count('?'),len(params))
                    self.assertIn('cl.event_type=\'left\'',sql)
                    self.assertIn('c.user_id=ANY(?::text[])',sql)
                    self.assertEqual(params[-3:],(ids is not None,ids or [],offset==0))
                    self.assertEqual(params[1],params[12])
                    self.assertLessEqual(params[16],params[1])
