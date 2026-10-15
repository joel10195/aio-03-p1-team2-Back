"""임시 SQLite DB. 기존 테이블은 데이터 호환을 위해 유지합니다.

카메라·분석·이미지 테이블은 기존 데이터의 연결 관계를 보존하기 위한
정의이며, 현재 앱은 해당 데이터 생성·분석 조회 API를 제공하지 않습니다.
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL,
 role TEXT NOT NULL CHECK(role IN ('user','admin')), created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cameras (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, name TEXT NOT NULL,
 key_hash TEXT NOT NULL UNIQUE, away_mode INTEGER NOT NULL DEFAULT 0,
 last_seen_at TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, camera_id TEXT NOT NULL REFERENCES cameras(id),
 client_event_id TEXT NOT NULL, detected_at TEXT NOT NULL, created_at TEXT NOT NULL,
 away_mode_at_detection INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending'
 CHECK(status IN ('pending','completed','failed')), analysis TEXT,
 UNIQUE(camera_id,client_event_id)
);
CREATE TABLE IF NOT EXISTS analysis_attempts (
 attempt_id TEXT PRIMARY KEY, event_id TEXT NOT NULL REFERENCES events(id),
 status TEXT NOT NULL CHECK(status IN ('completed','failed')), latency_ms INTEGER NOT NULL,
 model TEXT NOT NULL, prompt_version TEXT NOT NULL, error_code TEXT,
 error_message TEXT, http_status INTEGER, created_at TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS images (
 id TEXT PRIMARY KEY, event_id TEXT NOT NULL REFERENCES events(id),
 content_hash TEXT NOT NULL, captured_at TEXT NOT NULL, path TEXT NOT NULL,
 UNIQUE(event_id,content_hash)
);
CREATE TABLE IF NOT EXISTS notifications (
 id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id TEXT NOT NULL,
 event_id TEXT NOT NULL REFERENCES events(id), camera_id TEXT NOT NULL REFERENCES cameras(id),
 kind TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL,
 read INTEGER NOT NULL DEFAULT 0, alert_eligible INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS feedback (
 id TEXT PRIMARY KEY, owner_id TEXT NOT NULL, event_id TEXT NOT NULL REFERENCES events(id),
 rating TEXT NOT NULL CHECK(rating IN ('good','bad')), comment TEXT NOT NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE(owner_id,event_id)
);
CREATE INDEX IF NOT EXISTS events_owner_time ON events(owner_id,detected_at DESC);
CREATE INDEX IF NOT EXISTS notifications_owner_id ON notifications(owner_id,id);
CREATE INDEX IF NOT EXISTS attempts_time ON analysis_attempts(created_at);
"""


class Database:
    def __init__(self, path: Path):
        self.path = path
        with self.connect() as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        # 요청마다 연결하고 FK 검사를 활성화합니다. 오류가 발생하면 롤백합니다.
        connection = sqlite3.connect(self.path, timeout=15)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()
