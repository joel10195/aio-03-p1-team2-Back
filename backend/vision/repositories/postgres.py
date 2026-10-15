"""비전 전용 PostgreSQL 연결. 서버에서만 사용하는 DB 주소를 받습니다."""

from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row


class MotionDatabase:
    def __init__(self, url: str):
        self.url = url

    @contextmanager
    def connect(self):
        # 정상 종료는 commit, 예외는 rollback. 요청·작업 사이에 연결을 공유하지 않습니다.
        with psycopg.connect(
            self.url,
            row_factory=dict_row,
            connect_timeout=5,
            options="-c search_path=public -c statement_timeout=10000",
        ) as connection:
            yield connection
