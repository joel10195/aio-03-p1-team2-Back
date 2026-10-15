"""관리자 피드백 목록 조회."""

from backend.common.repository import BaseRepository


class AdminRepository(BaseRepository):
    def feedback_page(self, limit, offset):
        with self.db.connect() as c:
            total = c.execute("SELECT count(*) FROM feedback").fetchone()[0]
            items = [
                dict(x)
                for x in c.execute(
                    "SELECT * FROM feedback ORDER BY created_at DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                )
            ]
        return {"total": total, "items": items, "limit": limit, "offset": offset}
