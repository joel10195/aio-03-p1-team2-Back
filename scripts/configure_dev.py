"""기존 native Supabase 스택의 연결 정보를 .env.dev.local에 동기화합니다."""

import argparse
import json
import os
import subprocess
from pathlib import Path
from urllib.parse import urlparse

from dotenv import dotenv_values, set_key, unset_key

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stack-id", help="supabase stack list에서 확인한 기존 스택 ID"
    )
    parser.add_argument("--workdir", type=Path, default=ROOT / "backend/vision/.local")
    args = parser.parse_args()
    target = ROOT / ".env.dev.local"
    current = dotenv_values(target)
    stack_id = args.stack_id or current.get("SUPABASE_STACK_ID")
    command = [
        "supabase",
        "stack",
        "status",
        "--workdir",
        str(args.workdir.resolve()),
        "--output-format",
        "json",
    ]
    if stack_id:
        command.extend(["--stack-id", stack_id])
    response = subprocess.run(
        command, check=False, capture_output=True, text=True, timeout=30
    )
    if response.returncode:
        raise SystemExit(
            "기존 로컬 스택을 찾지 못했습니다. --stack-id로 기존 스택 ID를 지정하세요."
        )
    status = json.loads(response.stdout)
    if status["runtime"] != "native":
        raise SystemExit("개발 환경에는 Docker 없는 native Supabase 스택을 지정하세요.")
    exported = status["env"]
    values = {
        "APP_ENV": "dev-local",
        "AUTH_PROVIDER": "supabase",
        "SUPABASE_STACK_ID": status["identity"]["id"],
        "SUPABASE_URL": exported["API_URL"],
        "SUPABASE_PUBLISHABLE_KEY": exported["PUBLISHABLE_KEY"],
        "SUPABASE_SECRET_KEY": exported["SECRET_KEY"],
        "DATA_DIR": current.get("DATA_DIR") or str(ROOT / "backend/vision/.local/data"),
        "MOTION_MODEL_PATH": current.get("MOTION_MODEL_PATH")
        or str(ROOT / "backend/vision/.local/models/yolo11n.pt"),
        "MOTION_DEVICE": current.get("MOTION_DEVICE") or "cpu",
    }
    for key in ("SUPABASE_URL",):
        if urlparse(values[key]).hostname not in {"localhost", "127.0.0.1", "::1"}:
            raise SystemExit("로컬 주소가 아니므로 개발 환경 파일을 생성하지 않습니다.")
    with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT, 0o600), "a"):
        pass
    target.chmod(0o600)
    for key, value in values.items():
        set_key(target, key, value)
    for key in ("SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY", "VISION_DATABASE_URL"):
        if key in current:
            unset_key(target, key)
    print(".env.dev.local 동기화 완료 (native Supabase, 비밀 키는 출력하지 않음)")
    print("APP_ENV=dev-local uv run uvicorn backend.main:app --reload --no-access-log")


if __name__ == "__main__":
    main()
