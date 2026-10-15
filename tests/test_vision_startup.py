"""비전 시작의 OS 호환성과 프로세스 잠금 해제를 검증합니다."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from filelock import FileLock

from backend.config import Settings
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
settings = Settings(
    data_dir=Path(sys.argv[1]), auth_provider='local',
    vision_database_url='', jwt_secret='test-' + 'x' * 40,
)
with TestClient(create_app(settings)) as client:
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
from backend.vision.composition import build_motion_services
settings = Settings(data_dir=Path(sys.argv[1]), vision_database_url='postgresql://unused')
try:
    with build_motion_services(settings):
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
    def unavailable_database(url):
        raise ConnectionError("database unavailable")

    monkeypatch.setattr(composition, "MotionDatabase", unavailable_database)
    settings = Settings(data_dir=tmp_path, vision_database_url="postgresql://unused")
    with pytest.raises(ConnectionError, match="database unavailable"):
        with composition.build_motion_services(settings):
            pass
    with FileLock(tmp_path / "motion" / ".runtime.lock", timeout=0):
        pass


def test_shutdown_on_another_thread_releases_file_lock(tmp_path, monkeypatch):
    @contextmanager
    def database_connection():
        yield SimpleNamespace(
            execute=lambda query: SimpleNamespace(fetchone=lambda: {"locked": True}),
            commit=lambda: None,
        )

    monkeypatch.setattr(
        composition, "MotionDatabase",
        lambda url: SimpleNamespace(connect=database_connection),
    )
    monkeypatch.setattr(
        composition, "MotionRepository",
        lambda db: SimpleNamespace(recover=lambda: None, start_run=None, finish_run=None),
    )
    monkeypatch.setattr(
        composition, "SupabasePhotoStore",
        lambda *args: SimpleNamespace(close=lambda: None),
    )
    monkeypatch.setattr(
        composition, "IngestionWorker",
        lambda *args: SimpleNamespace(start=lambda: None, close=lambda: None, notify=None),
    )
    settings = Settings(
        data_dir=tmp_path, vision_database_url="postgresql://unused", gemini_api_key="",
    )
    context = composition.build_motion_services(settings)
    with ThreadPoolExecutor(max_workers=1) as startup, ThreadPoolExecutor(max_workers=1) as shutdown:
        startup.submit(context.__enter__).result(timeout=5)
        try:
            with pytest.raises(composition.Timeout):
                with FileLock(tmp_path / "motion" / ".runtime.lock", timeout=0):
                    pass
        finally:
            shutdown.submit(context.__exit__, None, None, None).result(timeout=5)
    with FileLock(tmp_path / "motion" / ".runtime.lock", timeout=0):
        pass
