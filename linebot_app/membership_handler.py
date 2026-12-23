from __future__ import annotations
import json
import logging
from fastapi import HTTPException
from linebot.v3.messaging import TextMessage, ReplyMessageRequest, PushMessageRequest
from .config import settings
from .database import db_connect
from .group_names import group_name_for
from .line_utils import field, source_identity, event_occurred_at
from .services import record_membership_event
from .message_handler import display_name_for

log = logging.getLogger("linebot")
MAX_REPLY_CHARS = settings.max_reply_chars

async def handle_membership(event, api, event_type):
    if event_type in {"memberJoined", "memberLeft"}:
        source = field(event, "source")
        _, chat_id, source_type = source_identity(source)
        raw_chat_id = field(source, "group_id", "groupId", "room_id", "roomId")
        if not chat_id or not raw_chat_id:
            log.info("대화방 식별 정보가 없어 입퇴장 이벤트를 건너뜁니다.")
            return
        membership_type = "joined" if event_type == "memberJoined" else "left"
        event_id = field(event, "webhook_event_id", "webhookEventId")
        occurred_at = event_occurred_at(event)
        chat_name = await group_name_for(chat_id, api)
        if not chat_name:
            chat_name = ("그룹" if source_type == "group" else "대화방") + f" ({str(raw_chat_id)[-6:]})"
        membership_payload = field(event, "joined" if membership_type == "joined" else "left")
        members = field(membership_payload, "members", default=[]) or []
        welcome_lines = []
        for member in members:
            member_id = field(member, "user_id", "userId")
            if not member_id:
                continue
            try:
                inserted = await record_membership_event(
                    event_id, chat_id, str(member_id), membership_type, occurred_at, chat_name
                )
            except Exception:
                log.exception("입퇴장 이벤트를 저장하지 못했습니다.")
                raise HTTPException(status_code=500, detail="입퇴장 기록 저장 중 오류가 발생했습니다.")

            if inserted and membership_type == "joined":
                async with db_connect() as db:
                    welcome_row = await (await db.execute(
                        "SELECT value FROM bot_metadata WHERE key=?",
                        (f"welcome:{chat_id}",),
                    )).fetchone()
                if welcome_row and welcome_row["value"]:
                    try:
                        welcome_config = json.loads(welcome_row["value"])
                        if welcome_config.get("enabled") and welcome_config.get("message"):
                            member_name = await display_name_for(
                                source_type, str(raw_chat_id), str(member_id), api,
                                force_refresh=True,
                            ) or "새 멤버"
                            welcome_text = welcome_config["message"].replace("{이름}", member_name)
                            welcome_text = welcome_text.replace("{user_id}", str(member_id))
                            welcome_lines.append(welcome_text)
                    except Exception:
                        log.exception("입장 환영 문구를 준비하지 못했습니다.")

        if welcome_lines:
            try:
                welcome_message = TextMessage(text="\n\n".join(welcome_lines)[:MAX_REPLY_CHARS])
                reply_token = field(event, "reply_token", "replyToken")
                if reply_token:
                    await api.reply_message(ReplyMessageRequest(
                        reply_token=reply_token, messages=[welcome_message]
                    ))
                else:
                    await api.push_message(PushMessageRequest(
                        to=str(raw_chat_id), messages=[welcome_message]
                    ))
            except Exception:
                log.exception("입장 환영 메시지를 전송하지 못했습니다.")

