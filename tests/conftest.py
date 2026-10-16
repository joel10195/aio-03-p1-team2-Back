"""DB 없이 실제 공용 SDK·Auth 경계를 통과하는 웹 테스트 자원."""

import time
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from backend import main
from backend.common.supabase import SupabaseResources, create_supabase_client
from backend.config import Settings
from backend.vision.config import VisionSettings


@pytest.fixture
def api_environment(monkeypatch):
    users = {}
    seen = []
    auth_handler = []
    settings = Settings(
        app_env="test", auth_provider="supabase",
        supabase_url="https://project.example.com",
        supabase_publishable_key="sb_publishable_test",
        supabase_secret_key="sb_secret_test",
        cors_origins=["http://localhost:5173"],
    )

    def handler(request):
        seen.append(request)
        assert request.headers["apikey"] == settings.supabase_publishable_key
        if request.url.path != "/auth/v1/user":
            assert auth_handler, "unexpected Auth request"
            return auth_handler[0](request)
        user = users.get(request.headers.get("authorization"))
        return httpx.Response(200, json=user) if user else httpx.Response(401, json={})

    @asynccontextmanager
    async def resources(config):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            yield SupabaseResources(config, http, await create_supabase_client(config, http))

    def headers(role="user", seconds=60):
        owner = str(uuid4())
        access = jwt.encode({"sub": owner, "exp": time.time() + seconds}, "test-" + "x" * 40)
        authorization = "Bearer " + access
        users[authorization] = {"id": owner, "app_metadata": {"role": role}}
        return {"Authorization": authorization}, owner

    monkeypatch.setattr(main, "build_supabase", resources)
    app = main.create_app(settings, VisionSettings(enabled=False))
    # 미전환 기능은 라우터 계약만 검사합니다. 이 대역은 운영 코드에 주입하지 않습니다.
    app.state.repo = SimpleNamespace(
        events_repo=Mock(), notifications_repo=Mock(), feedback_repo=Mock(), admin_repo=Mock(),
    )
    return SimpleNamespace(app=app, headers=headers, users=users, seen=seen, auth_handler=auth_handler)


@pytest.fixture
def client(api_environment):
    with TestClient(api_environment.app) as client:
        yield client
