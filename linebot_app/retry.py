"""Bounded retries for read-only remote calls; never replay message sends."""
import asyncio

async def retry_read(call, *, attempts=3, delay=.4):
    for i in range(attempts):
        try:
            return await call()
        except Exception as exc:
            if getattr(exc,'status',None) not in (429,500,502,503,504) or i+1==attempts:
                raise
            await asyncio.sleep(delay*2**i)
