from __future__ import annotations
import logging
from fastapi import APIRouter, HTTPException, Request
from linebot.v3.exceptions import InvalidSignatureError
from linebot.v3.webhook import WebhookParser
from linebot.v3.webhooks import MessageEvent
from .config import settings
from .line_utils import field, source_identity
from .services import group_name_for
from .membership_handler import handle_membership
from .message_handler import handle_message
from .unsend import handle_unsend

log = logging.getLogger("linebot")
router = APIRouter()
parser = WebhookParser(settings.line_channel_secret)

@router.post("/callback")
async def callback(request: Request):
    signature = request.headers.get("X-Line-Signature")
    if not signature:
        raise HTTPException(status_code=400, detail="LINE 서명 헤더가 없습니다.")
    body_bytes = await request.body()
    try:
        events = parser.parse(body_bytes.decode("utf-8"), signature)
    except InvalidSignatureError:
        raise HTTPException(status_code=400, detail="LINE 서명이 올바르지 않습니다.")
    except Exception:
        log.exception("웹훅 요청 본문을 해석하지 못했습니다.")
        raise HTTPException(status_code=400, detail="웹훅 요청 형식이 올바르지 않습니다.")

    api = request.app.state.line_api
    for event in events:
        event_type = str(field(event, "type", default="") or "")
        if event_type == "unsend":
            await handle_unsend(event)
            continue
        if event_type in {"memberJoined", "memberLeft"}:
            await handle_membership(event, api, event_type)
            continue
        if event_type == "join":
            _, joined_chat_id, _ = source_identity(field(event, "source"))
            await group_name_for(joined_chat_id, api, force=True)
        if isinstance(event, MessageEvent):
            await handle_message(request, event, api)
    return {"status": "ok"}
