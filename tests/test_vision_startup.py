"""비전 시작의 OS 호환성과 프로세스 잠금 해제를 검증합니다."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from filelock import FileLock

from backend.config import Settings
from backend.vision.config import VisionSettings
from backend.vision import composition


ROOT = Path(__file__).resolve().parents[1]


def test_app_starts_without_fcntl(tmp_path):
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            """
import sys
from pathlib import Path
sys.modules['fcntl'] = None
from fastapi.testclient import TestClient
from backend.main import create_app
from backend.config import Settings
from backend.vision.config import VisionSettings
settings = Settings(
    app_env='test', auth_provider='supabase',
    supabase_url='https://project.example.com',
    supabase_publishable_key='test-public', supabase_secret_key='test-service',
)
with TestClient(create_app(settings, VisionSettings(enabled=False))) as client:
    assert client.get('/health').status_code == 200
""",
            str(tmp_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_second_process_cannot_start_with_same_data_dir(tmp_path):
    lock_path = tmp_path / "motion" / ".runtime.lock"
    lock_path.parent.mkdir()
    with FileLock(lock_path, timeout=0):
        result = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                """
import sys
from pathlib import Path
from backend.config import Settings
from backend.vision.config import VisionSettings
from backend.vision.composition import build_motion_services
settings = Settings(auth_provider='supabase', supabase_url='https://project.example.com', supabase_secret_key='test-service')
vision = VisionSettings(data_dir=Path(sys.argv[1]), jwt_secret='x' * 40, gemini_api_key='')
try:
    with build_motion_services(settings, vision):
        raise AssertionError('A second worker must not start')
except RuntimeError as exc:
    assert 'worker 1개' in str(exc), str(exc)
""",
                str(tmp_path),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=20,
        )
    assert result.returncode == 0, result.stdout + result.stderr


def test_failed_startup_releases_file_lock(tmp_path, monkeypatch):
    def unavailable_database(*args):
        raise ConnectionError("database unavailable")

    monkeypatch.setattr(composition, "build_worker_supabase", unavailable_database)
    settings = Settings(
        auth_provider="supabase",
        supabase_url="https://project.example.com",
        supabase_secret_key="test-service",
    )
    vision = VisionSettings(data_dir=tmp_path, jwt_secret="x" * 40, gemini_api_key="")
    with pytest.raises(ConnectionError, match="database unavailable"):
        with composition.build_motion_services(
            settings, vision, supabase=SimpleNamespace()
        ):
            pass
    with FileLock(tmp_path / "motion" / ".runtime.lock", timeout=0):
        pass


def test_shutdown_on_another_thread_releases_file_lock(tmp_path, monkeypatch):
    monkeypatch.setattr(
        composition,
        "MotionRepository",
        lambda db: SimpleNamespace(
            check_schema=lambda: None,
            recover=lambda: None,
            start_run=None,
            finish_run=None,
        ),
    )
    monkeypatch.setattr(
        composition,
        "SupabasePhotoStore",
        lambda *args: SimpleNamespace(close=lambda: None),
    )
    monkeypatch.setattr(
        composition,
        "IngestionWorker",
        lambda *args: SimpleNamespace(
            start=lambda: None, close=lambda: None, notify=None
        ),
    )
    settings = Settings(
        auth_provider="supabase",
        supabase_url="https://project.example.com",
        supabase_secret_key="test-service",
    )
    vision = VisionSettings(data_dir=tmp_path, jwt_secret="x" * 40, gemini_api_key="")
    shared = SimpleNamespace(server=SimpleNamespace(), http=SimpleNamespace())
    context = composition.build_motion_services(settings, vision, supabase=shared)
    with (
        ThreadPoolExecutor(max_workers=1) as startup,
        ThreadPoolExecutor(max_workers=1) as shutdown,
    ):
        startup.submit(context.__enter__).result(timeout=5)
        try:
            with pytest.raises(composition.Timeout):
                with FileLock(tmp_path / "motion" / ".runtime.lock", timeout=0):
                    pass
        finally:
            shutdown.submit(context.__exit__, None, None, None).result(timeout=5)
    with FileLock(tmp_path / "motion" / ".runtime.lock", timeout=0):
        pass
