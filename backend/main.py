"""실행: uv run uvicorn backend.main:app --reload --no-access-log"""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend.config import Settings
from backend.database import Database
from backend.common.repositories import Repository
from backend.login.services.security import password_hash
from backend.login.router import router as login_router
from backend.notifications.router import router as notifications_router
from backend.feedback.router import router as feedback_router
from backend.admin.router import router as admin_router


def create_app(settings: Settings | None = None):
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        settings.prepare()
        app.state.settings = settings
        app.state.repo = Repository(Database(settings.data_dir / "notecam.sqlite3"))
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
            "Last-Event-ID",
        ],
    )
    for router in (login_router, notifications_router, feedback_router, admin_router):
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
