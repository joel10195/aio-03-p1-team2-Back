"""환경 설정. 실제 비밀번호와 키는 .env에만 둡니다."""

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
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
    supabase_anon_key: str = field(
        default_factory=lambda: os.getenv("SUPABASE_ANON_KEY", "")
    )
    frame_ttl: int = 10
    ticket_seconds: int = 60

    def prepare(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        if self.auth_provider not in {"local", "supabase"}:
            raise ValueError("AUTH_PROVIDER는 local 또는 supabase여야 합니다.")
        if self.auth_provider == "supabase" and not (
            self.supabase_url.startswith("https://") and self.supabase_anon_key
        ):
            raise ValueError("Supabase Auth URL과 anon key를 설정하세요.")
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
