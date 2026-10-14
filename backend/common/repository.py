"""공통 DB 연결과 행·시간 변환."""

from datetime import datetime, timezone


def now():
    return datetime.now(timezone.utc).isoformat()


def row(value):
    return dict(value) if value else None


class BaseRepository:
    def __init__(self, db):
        self.db = db
