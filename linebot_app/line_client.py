"""LINE SDK 클라이언트 생성과 종료를 캡슐화한다."""
from linebot.v3.messaging import AsyncApiClient, AsyncMessagingApi, AsyncMessagingApiBlob, Configuration


def create_line_clients(access_token: str):
    if not access_token:
        raise RuntimeError("LINE 채널 액세스 토큰이 설정되지 않았습니다.")
    client = AsyncApiClient(Configuration(access_token=access_token))
    return client, AsyncMessagingApi(client), AsyncMessagingApiBlob(client)


async def close_line_client(client) -> None:
    if client is not None:
        await client.close()

# 앙