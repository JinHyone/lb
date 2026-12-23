"""백그라운드 정리 작업의 실행과 종료를 관리한다."""
import asyncio
import logging

from .config import settings
from .monitoring import record_job
from .services import cleanup_old_data

log = logging.getLogger("linebot.scheduler")


async def cleanup_loop(notify_error=None) -> None:
    while True:
        try:
            await cleanup_old_data()
            record_job("cleanup", True)
        except asyncio.CancelledError:
            raise
        except Exception:
            record_job("cleanup", False)
            log.exception("예약된 데이터 정리 작업에 실패했습니다.")
            if notify_error: notify_error()
        await asyncio.sleep(settings.cleanup_interval_seconds)


def start_cleanup_task(notify_error=None) -> asyncio.Task:
    return asyncio.create_task(cleanup_loop(notify_error), name="database-cleanup")


async def stop_task(task: asyncio.Task | None) -> None:
    if task is None:
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
