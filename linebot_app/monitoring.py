"""Bounded, process-local operational counters; never retain request content."""

from time import monotonic
from datetime import datetime, timezone
import asyncio
import logging


started = monotonic()
requests = 0
errors = 0
elapsed = 0.0
jobs = {}


def record_request(status, seconds):
    global requests, errors, elapsed
    requests += 1
    errors += int(status >= 500)
    elapsed += max(0, seconds)


def record_job(name, ok):
    if not ok: add_error("백그라운드",name)
    jobs[name] = {'ok': bool(ok), 'at': datetime.now(timezone.utc).isoformat()}


def snapshot():
    return {'uptime_seconds': int(monotonic()-started), 'requests': requests,
            'errors': errors, 'average_ms': round(elapsed*1000/max(1, requests), 1),
            'jobs': dict(jobs)}


# error_alerts
"""Rate-limited operational alerts; no request data or exception text is sent."""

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

from collections import deque
logs=deque(maxlen=300)
webhook={'count':0,'errors':0,'ms':0.0}

def add_error(area,kind):
    logs.appendleft(dict(at=datetime.now(timezone.utc).isoformat(),area=area,kind=kind))

def observe(path,status,seconds,error):
    callback=path=='/callback'
    if callback:
        webhook['count']+=1
        webhook['errors']+=int(status>=400)
        webhook['ms']+=(1000*seconds-webhook['ms'])/webhook['count']
    if status>=500 or (callback and status>=400):
        add_error('웹훅' if callback else '관리 화면' if path.startswith('/api/dashboard/') else '서버',error or str(status))
