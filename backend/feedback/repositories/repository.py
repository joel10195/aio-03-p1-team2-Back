"""feedback 기능의 SQL과 저장·조회 처리."""

from uuid import uuid4
from backend.common.repository import BaseRepository, now, row


class FeedbackRepository(BaseRepository):
    def feedback(self, event, owner_id, payload):
        with self.db.connect() as c:
            stamp = now()
            c.execute(
                "INSERT INTO feedback VALUES (?,?,?,?,?,?,?) ON CONFLICT(owner_id,event_id) DO UPDATE SET rating=excluded.rating,comment=excluded.comment,updated_at=excluded.updated_at",
                (
                    str(uuid4()),
                    owner_id,
                    event["id"],
                    payload.rating,
                    payload.comment,
                    stamp,
                    stamp,
                ),
            )
            return row(
                c.execute(
                    "SELECT * FROM feedback WHERE owner_id=? AND event_id=?",
                    (owner_id, event["id"]),
                ).fetchone()
            )
