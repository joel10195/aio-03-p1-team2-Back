"""login 기능의 SQL과 저장·조회 처리."""

import sqlite3
from uuid import uuid4
from fastapi import HTTPException
from backend.common.repository import BaseRepository, now, row


class LoginRepository(BaseRepository):
    def create_user(self, username, password_hash, role="user"):
        identifier = str(uuid4())
        try:
            with self.db.connect() as c:
                c.execute(
                    "INSERT INTO users VALUES (?,?,?,?,?)",
                    (identifier, username, password_hash, role, now()),
                )
        except sqlite3.IntegrityError:
            raise HTTPException(409, "이미 사용 중인 사용자 이름입니다.")
        return self.user_by_id(identifier)


    def user_by_name(self, username):
        with self.db.connect() as c:
            return row(
                c.execute(
                    "SELECT * FROM users WHERE username=?", (username,)
                ).fetchone()
            )


    def user_by_id(self, identifier):
        with self.db.connect() as c:
            return row(
                c.execute("SELECT * FROM users WHERE id=?", (identifier,)).fetchone()
            )
