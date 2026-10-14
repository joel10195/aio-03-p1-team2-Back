"""notifications 기능의 SQL과 저장·조회 처리."""

from fastapi import HTTPException
from backend.common.repository import BaseRepository, row


class NotificationRepository(BaseRepository):
    def notifications(self, owner_id, limit=50, after=0, unread=False):
        with self.db.connect() as c:
            query = "SELECT * FROM notifications WHERE owner_id=? AND id>? AND kind='motion'"
            if unread:
                query += " AND read=0"
            return [
                dict(x)
                for x in c.execute(
                    query + " ORDER BY id LIMIT ?", (owner_id, after, limit)
                )
            ]


    def notifications_latest(self, owner_id, limit, offset):
        with self.db.connect() as c:
            total = c.execute(
                "SELECT count(*) FROM notifications WHERE owner_id=? AND kind='motion'", (owner_id,)
            ).fetchone()[0]
            items = [
                dict(x)
                for x in c.execute(
                    "SELECT * FROM notifications WHERE owner_id=? AND kind='motion' ORDER BY id DESC LIMIT ? OFFSET ?",
                    (owner_id, limit, offset),
                )
            ]
        return {"items": items, "total": total, "limit": limit, "offset": offset}


    def mark_read(self, owner_id, identifier):
        with self.db.connect() as c:
            if not c.execute(
                "UPDATE notifications SET read=1 WHERE owner_id=? AND id=? AND kind='motion'",
                (owner_id, identifier),
            ).rowcount:
                raise HTTPException(404, "알림을 찾을 수 없습니다.")
            return row(
                c.execute(
                    "SELECT * FROM notifications WHERE id=?", (identifier,)
                ).fetchone()
            )
