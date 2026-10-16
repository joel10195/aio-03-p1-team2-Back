"""요청별 사용자 헤더와 서버 키를 분리하고 HTTP 연결 풀만 공유합니다."""

import httpx
from supabase import Client, create_client
from supabase.lib.client_options import SyncClientOptions

from backend.config import Settings


def motion_client(
    settings: Settings, http: httpx.Client, *, token: str | None = None
) -> Client:
    client = create_client(
        settings.supabase_url,
        settings.supabase_publishable_key if token else settings.supabase_secret_key,
        options=SyncClientOptions(
            httpx_client=http,
            headers={"Authorization": f"Bearer {token}"} if token else {},
            persist_session=False,
            auto_refresh_token=False,
        ),
    )
    if not token and settings.supabase_secret_key.startswith("sb_secret_"):
        # SDK 기본 Bearer 헤더에서 JWT가 아닌 secret 키를 제외합니다.
        client.options.headers.pop("Authorization", None)
    return client
