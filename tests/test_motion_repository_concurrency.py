"""실제 PostgreSQL에서 사건 등록·종료의 동시성을 검증합니다.

TEST_POSTGRES_DSN을 지정하면 실행합니다. 테스트마다 임시 스키마를 만들고
정리하므로 기존 public 테이블과 데이터는 사용하지 않습니다.
"""

import os
import queue
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import dict_row

from backend.vision.errors import Conflict
from backend.vision.models.manifests import BundleManifest
from backend.vision.repositories.motion_repository import MotionRepository
from backend.vision.repositories.postgres import MotionDatabase


class SchemaDatabase(MotionDatabase):
    def __init__(self, dsn, schema):
        super().__init__(dsn)
        self.schema = schema

    @contextmanager
    def connect(self):
        with psycopg.connect(
            self.url, row_factory=dict_row, connect_timeout=5,
            options=f"-c search_path={self.schema} -c statement_timeout=10000",
        ) as connection:
            yield connection


class ObservedDatabase:
    """실제 SQL을 실행하면서 테스트가 두 트랜잭션의 순서를 조절합니다."""

    def __init__(self, database, *, before=None, after=None):
        self.database, self.before, self.after = database, before, after

    @contextmanager
    def connect(self):
        with self.database.connect() as connection:
            def execute(query, parameters=()):
                if self.before is not None:
                    self.before(connection, query)
                cursor = connection.execute(query, parameters)
                if self.after is not None:
                    self.after(connection, query)
                return cursor

            yield SimpleNamespace(execute=execute)


@pytest.fixture
def capture():
    dsn = os.getenv("TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("PostgreSQL 통합 테스트에는 TEST_POSTGRES_DSN이 필요합니다.")
    schema = "motion_test_" + uuid4().hex
    database = SchemaDatabase(dsn, schema)
    with psycopg.connect(dsn, autocommit=True) as control:
        control.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            with database.connect() as connection:
                connection.execute("CREATE TABLE cameras(id UUID PRIMARY KEY, owner_id UUID NOT NULL)")
                # 서비스가 사용하는 실제 촬영·분석 테이블 DDL을 적용합니다.
                # Auth/RLS/Storage는 이 DB 동시성 검사의 범위에 포함하지 않습니다.
                ddl = (
                    Path(__file__).resolve().parents[1]
                    / "backend/vision/repositories/schema.sql"
                ).read_text()
                tables = ddl.split("BEGIN;", 1)[1].split(
                    "CREATE INDEX IF NOT EXISTS motion_runs_camera_time", 1
                )[0]
                connection.execute(tables.replace("public.", ""))
                connection.execute(
                    "CREATE TABLE motion_analysis_questions("
                    "user_id UUID PRIMARY KEY, question TEXT NOT NULL, updated_at TIMESTAMPTZ)"
                )
                owner_id, camera_id = str(uuid4()), str(uuid4())
                connection.execute("INSERT INTO cameras VALUES (%s,%s)", (camera_id, owner_id))

            repository = MotionRepository(database)
            run_id = uuid4().hex
            repository.create_run(run_id, camera_id, {})
            repository.start_run(run_id, datetime.now(UTC))
            bundle = BundleManifest(
                schema_version=1, run_id=run_id, event_id=run_id + "_e000001",
                part_index=1, start_sec=0, end_sec=10, trigger_sec=3,
                episode_end=False, context_complete=True, evidence_complete=True,
                images=[{"path": "test.jpg", "timestamp_sec": 3}],
            )
            yield SimpleNamespace(
                database=database, repository=repository, bundle=bundle,
                photos=[{"timestamp_sec": 3, "byte_size": 1, "sha256": "0" * 64}],
            )
        finally:
            control.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def wait_for_row_lock(database, waiting_pid, waiter):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        with database.connect() as connection:
            blockers = connection.execute(
                "SELECT pg_blocking_pids(%s) AS blockers", (waiting_pid,)
            ).fetchone()["blockers"]
        if blockers:
            return
        if waiter.done():
            waiter.result()
            pytest.fail("앞선 트랜잭션이 끝나기 전에 후속 작업이 완료됐습니다.")
        threading.Event().wait(0.01)
    pytest.fail("실행 행의 잠금 대기를 확인하지 못했습니다.")


@pytest.mark.parametrize("first", ["register", "finish"])
@pytest.mark.parametrize("terminal_status", ["stopped", "failed"])
def test_register_and_finish_serialize_on_run(capture, first, terminal_status):
    holder_reached = threading.Event()
    release_holder = threading.Event()
    waiting_pids = queue.Queue()
    prefixes = {
        "register": "SELECT r.*,c.owner_id FROM motion_runs",
        "finish": "UPDATE motion_runs SET status=",
    }
    second = "finish" if first == "register" else "register"

    def pause_holder(connection, query):
        if query.startswith(prefixes[first]):
            holder_reached.set()
            assert release_holder.wait(15), "앞선 트랜잭션의 잠금 해제를 기다리다 시간 초과됐습니다."

    def observe_waiter(connection, query):
        if query.startswith(prefixes[second]):
            waiting_pids.put(connection.execute("SELECT pg_backend_pid() AS pid").fetchone()["pid"])

    holder_repo = MotionRepository(ObservedDatabase(capture.database, after=pause_holder))
    waiter_repo = MotionRepository(ObservedDatabase(capture.database, before=observe_waiter))

    def operation(repository, name):
        if name == "register":
            return repository.register_bundle(capture.bundle, capture.photos)
        return repository.finish_run(capture.bundle.run_id, terminal_status, None)

    with ThreadPoolExecutor(max_workers=2) as executor:
        holder = executor.submit(operation, holder_repo, first)
        try:
            assert holder_reached.wait(5), "앞선 작업이 대상 행에 도달하지 못했습니다."
            waiter = executor.submit(operation, waiter_repo, second)
            wait_for_row_lock(capture.database, waiting_pids.get(timeout=5), waiter)
        finally:
            release_holder.set()
        holder.result(timeout=5)
        waiter.result(timeout=5)

    assert capture.repository.get_run(capture.bundle.run_id)["status"] == terminal_status
    assert capture.repository.get_event(capture.bundle.event_id)["capture_state"] == "interrupted"


@pytest.mark.parametrize("episode_end,expected", [(False, "interrupted"), (True, "closed")])
def test_late_bundle_preserves_terminal_capture_state(capture, episode_end, expected):
    capture.repository.finish_run(capture.bundle.run_id, "stopped", None)
    bundle = capture.bundle.model_copy(update={"episode_end": episode_end})
    capture.repository.register_bundle(bundle, capture.photos)
    assert capture.repository.get_event(bundle.event_id)["capture_state"] == expected


def test_ready_part_can_be_analyzed_while_event_is_collecting(capture):
    repository = capture.repository
    part_id = repository.register_bundle(capture.bundle, capture.photos)
    with pytest.raises(Conflict):
        repository.queue_auto_analysis(part_id, "test-model", "test question")
    for photo in repository.list_photos(part_id):
        repository.ready_photo(photo["id"])
    repository.queue_auto_analysis(part_id, "test-model", "test question")
    job = repository.claim_analysis()
    assert job["part_id"] == part_id
    assert job["status"] == "running"
    assert repository.get_run(capture.bundle.run_id)["status"] == "running"
    assert repository.get_event(capture.bundle.event_id)["capture_state"] == "collecting"
