"""LINE SDK 클라이언트 생성과 종료를 캡슐화한다."""

import asyncio



def create_line_clients(access_token: str):
    from linebot.v3.messaging import AsyncApiClient, AsyncMessagingApi, AsyncMessagingApiBlob, Configuration
    if not access_token:
        raise RuntimeError("LINE 채널 액세스 토큰이 설정되지 않았습니다.")
    client = AsyncApiClient(Configuration(access_token=access_token))
    return client, AsyncMessagingApi(client), AsyncMessagingApiBlob(client)


async def close_line_client(client) -> None:
    if client is not None:
        await client.close()


# retry
"""Bounded retries for read-only remote calls; never replay message sends."""

async def retry_read(call, *, attempts=3, delay=.4):
    for i in range(attempts):
        try:
            return await call()
        except Exception as exc:
            if getattr(exc,'status',None) not in (429,500,502,503,504) or i+1==attempts:
                raise
            await asyncio.sleep(delay*2**i)
