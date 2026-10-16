"""환경 설정. 실제 비밀번호와 키는 .env에만 둡니다."""

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

load_dotenv()


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR", "data")))
    cors_origins: list[str] = field(
        default_factory=lambda: os.getenv(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
    )
    auth_provider: str = field(
        default_factory=lambda: os.getenv("AUTH_PROVIDER", "local")
    )
    jwt_secret: str = field(default_factory=lambda: os.getenv("JWT_SECRET", ""))
    supabase_url: str = field(default_factory=lambda: os.getenv("SUPABASE_URL", ""))
    supabase_publishable_key: str = field(
        default_factory=lambda: os.getenv("SUPABASE_PUBLISHABLE_KEY", ""), repr=False
    )
    supabase_secret_key: str = field(
        default_factory=lambda: os.getenv("SUPABASE_SECRET_KEY", ""), repr=False
    )
    supabase_anon_key: str = field(
        default_factory=lambda: os.getenv("SUPABASE_ANON_KEY", ""), repr=False
    )
    vision_database_url: str = field(
        default_factory=lambda: os.getenv("VISION_DATABASE_URL", ""), repr=False
    )
    supabase_service_role_key: str = field(
        default_factory=lambda: os.getenv("SUPABASE_SERVICE_ROLE_KEY", ""), repr=False
    )
    ticket_seconds: int = 60
    motion_model_path: Path = field(
        default_factory=lambda: Path(
            os.getenv("MOTION_MODEL_PATH", "data/motion_module/models/yolo11n.pt")
        )
    )
    motion_device: str = field(
        default_factory=lambda: os.getenv("MOTION_DEVICE", "cpu")
    )
    motion_max_active_runs: int = field(
        default_factory=lambda: int(os.getenv("MOTION_MAX_ACTIVE_RUNS", "4"))
    )
    gemini_api_key: str = field(
        default_factory=lambda: os.getenv("GEMINI_API_KEY", ""), repr=False
    )
    gemini_model: str = field(
        default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
    )
    gemini_timeout_sec: float = 60
    gemini_max_image_bytes: int = 12 * 1024 * 1024

    def __post_init__(self):
        self.supabase_publishable_key = self.supabase_publishable_key or self.supabase_anon_key
        self.supabase_secret_key = self.supabase_secret_key or self.supabase_service_role_key
        # 기존 auth는 anon 이름을 읽습니다. 키 형식은 새 Publishable 키를 사용할 수 있습니다.
        self.supabase_anon_key = self.supabase_anon_key or self.supabase_publishable_key
        self.supabase_service_role_key = self.supabase_service_role_key or self.supabase_secret_key

    def prepare(self):
        if self.motion_max_active_runs < 1:
            raise ValueError("MOTION_MAX_ACTIVE_RUNS는 1 이상이어야 합니다.")
        if self.supabase_publishable_key.startswith("sb_secret_"):
            raise ValueError("SUPABASE_PUBLISHABLE_KEY에는 secret 키를 사용할 수 없습니다.")
        if self.supabase_secret_key.startswith("sb_publishable_"):
            raise ValueError("SUPABASE_SECRET_KEY에는 서버 전용 secret 키를 설정하세요.")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if self.auth_provider not in {"local", "supabase"}:
            raise ValueError("AUTH_PROVIDER는 local 또는 supabase여야 합니다.")
        url = urlparse(self.supabase_url)
        local_http = url.scheme == "http" and url.hostname in {
            "localhost",
            "127.0.0.1",
            "::1",
        }
        if self.auth_provider == "supabase" and not (
            (url.scheme == "https" or local_http) and self.supabase_anon_key
        ):
            raise ValueError("Supabase Auth URL과 anon key를 설정하세요.")
        if self.vision_database_url and not (
            self.auth_provider == "supabase" and self.supabase_service_role_key
        ):
            raise ValueError(
                "비전 DB 사용 시 Supabase Auth와 서버 전용 Storage 키가 필요합니다."
            )
        # 서버 재시작 후에도 로그인 토큰을 검증할 수 있도록 키를 보존합니다.
        path = self.data_dir / "jwt_secret"
        if not self.jwt_secret:
            try:
                with path.open("x", encoding="utf-8") as output:
                    output.write(secrets.token_urlsafe(48))
                path.chmod(0o600)
            except FileExistsError:
                pass
            self.jwt_secret = path.read_text().strip()
        if len(self.jwt_secret) < 32:
            raise ValueError("JWT_SECRET은 최소 32글자로 설정하세요.")
