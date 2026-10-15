"""피드백의 대상 이벤트 ID와 소유자만 조회합니다."""

from backend.common.repository import BaseRepository, row


class EventRepository(BaseRepository):
    def event(self, identifier):
        with self.db.connect() as c:
            return row(
                c.execute(
                    "SELECT id, owner_id FROM events WHERE id=?", (identifier,)
                ).fetchone()
            )
