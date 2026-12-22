"""백그라운드 정리 작업의 실행과 종료를 관리한다."""
import asyncio
import logging

from .config import settings
from .services import cleanup_old_data

log = logging.getLogger("linebot.scheduler")


async def cleanup_loop() -> None:
    while True:
        try:
            await cleanup_old_data()
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("예약된 데이터 정리 작업에 실패했습니다.")
        await asyncio.sleep(settings.cleanup_interval_seconds)


def start_cleanup_task() -> asyncio.Task:
    return asyncio.create_task(cleanup_loop(), name="database-cleanup")


async def stop_task(task: asyncio.Task | None) -> None:
    if task is None:
        return
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass

# 앙