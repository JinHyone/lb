"""Track LINE profile availability without inferring account deletion from 404."""
import asyncio
import logging
from .database import db_connect
from .line_client import retry_read
from .line_utils import field

log = logging.getLogger(__name__)


async def check_account(api, uid):
    try:
        profile = await retry_read(lambda: api.get_profile(uid))
        status = "available" if field(profile, "display_name", "displayName") else "unknown"
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        # LINE can return 404 for reasons other than account deletion.
        status = "unavailable" if str(getattr(exc, "status", "")) in ("404", "410") else "unknown"
    async with db_connect() as db:
        await db.conn.execute("""INSERT INTO line_account_checks(user_id,status,checked_at)
            VALUES($1,$2,now()) ON CONFLICT(user_id) DO UPDATE SET
            status=excluded.status,checked_at=excluded.checked_at""", uid, status)
    return status


_account_wakeup = None


def notify_account_check():
    if _account_wakeup is not None:
        _account_wakeup.set()


async def account_check_loop(api):
    """Check recently departed users at a bounded rate."""
    global _account_wakeup
    wakeup = asyncio.Event()
    _account_wakeup = wakeup
    while True:
        wakeup.clear()
        rows = []
        try:
            async with db_connect() as db:
                rows = await db.conn.fetch("""SELECT e.user_id FROM (
                    SELECT DISTINCT ON (chat_id,user_id) chat_id,user_id,event_type
                    FROM membership_events WHERE chat_id=(SELECT value FROM bot_metadata WHERE key='main_stats_room')
                    ORDER BY chat_id,user_id,occurred_at DESC,id DESC
                ) e JOIN users u USING(user_id) LEFT JOIN line_account_checks c USING(user_id)
                WHERE e.event_type='left' AND (c.checked_at IS NULL OR c.checked_at<now()-interval '1 day')
                ORDER BY c.checked_at NULLS FIRST LIMIT 10""")
            for row in rows:
                await check_account(api, row["user_id"])
                await asyncio.sleep(1)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.warning("LINE 프로필 상태 점검 실패", exc_info=True)
        # Drain a full batch promptly; otherwise wait for a departure or reconciliation.
        if len(rows) == 10:
            await asyncio.sleep(60)
            continue
        try:
            await asyncio.wait_for(wakeup.wait(), 1800)
        except TimeoutError:
            pass
