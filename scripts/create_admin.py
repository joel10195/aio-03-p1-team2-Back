"""관리자 계정은 서버 운영자가 터미널에서 생성합니다. API로 역할 변경은 불가합니다."""

from getpass import getpass
from backend.config import Settings
from backend.database import Database
from backend.repositories.repository import Repository
from backend.auth import password_hash
from backend.schemas import Register


def main():
    settings = Settings()
    settings.prepare()
    if settings.auth_provider != "local":
        raise SystemExit(
            "Supabase Auth 모드에서는 Supabase 관리 화면에서 app_metadata.role을 admin으로 설정하세요."
        )
    payload = Register(
        username=input("관리자 사용자 이름: ").strip(),
        password=getpass("관리자 비밀번호 (10글자 이상): "),
    )
    if payload.password != getpass("비밀번호 확인: "):
        raise SystemExit("비밀번호가 일치하지 않습니다.")
    repo = Repository(Database(settings.data_dir / "notecam.sqlite3"))
    user = repo.create_user(payload.username, password_hash(payload.password), "admin")
    print(f"관리자 계정 생성 완료: {user['username']}")


if __name__ == "__main__":
    main()
