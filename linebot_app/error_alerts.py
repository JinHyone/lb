"""Rate-limited operational alerts; no request data or exception text is sent."""
import asyncio
import logging
from time import monotonic

log = logging.getLogger(__name__)

class ErrorAlerts:
    def __init__(self, interval=900):
        self.interval = interval
        self.last = None
        self.pending = None

    def notify(self, sender):
        now = monotonic()
        if self.pending and not self.pending.done():
            return
        if self.last is not None and now-self.last < self.interval:
            return
        self.last = now
        self.pending = asyncio.create_task(self._send(sender))

    async def _send(self, sender):
        try:
            await sender()
        except Exception:
            log.warning('관리자 오류 알림 발송 실패')

    async def close(self):
        if self.pending and not self.pending.done():
            self.pending.cancel()
            await asyncio.gather(self.pending, return_exceptions=True)

async def send_server_alert(api):
    from .database import db_connect
    from .reports import meta
    from linebot.v3.messaging import PushMessageRequest, TextMessage
    async with db_connect() as db:
        room = await meta(db, 'admin_report_room')
    if room and ':' in room:
        await api.push_message(PushMessageRequest(to=room.split(':',1)[1], messages=[TextMessage(text='서버 오류가 발생했어요. 관리자 대시보드와 서버 로그를 확인해 주세요.')]))
