"""실행: uv run uvicorn backend.main:app --reload --no-access-log"""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend.config import Settings
from backend.database import Database
from backend.repositories.repository import Repository
from backend.auth import password_hash
from backend.services.stream_service import FrameHub
from backend.routers import (
    auth_routes,
    cameras,
    events,
    notifications,
    feedback,
    admin,
    streams,
)


def create_app(settings: Settings | None = None):
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        settings.prepare()
        app.state.settings = settings
        app.state.repo = Repository(Database(settings.data_dir / "notecam.sqlite3"))
        app.state.frames = FrameHub()
        app.state.auth_limits = {}
        app.state.dummy_hash = password_hash("nonexistent-user-password")
        yield

    app = FastAPI(
        title="NoteCam 백엔드",
        version="0.1.0",
        lifespan=lifespan,
        description="민철 담당 API. 임시 SQLite DB와 로컬 로그인으로 실행하며 추후 Supabase DB로 교체합니다.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[x.strip() for x in settings.cors_origins],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Camera-Key",
            "Last-Event-ID",
        ],
    )
    for router in (
        auth_routes.router,
        cameras.router,
        events.router,
        notifications.router,
        feedback.router,
        admin.router,
        streams.router,
    ):
        app.include_router(router)

    @app.get("/health", tags=["상태"])
    def health():
        return {
            "status": "ok",
            "database": "sqlite",
            "auth_provider": settings.auth_provider,
            "version": "0.1.0",
        }

    return app


app = create_app()
