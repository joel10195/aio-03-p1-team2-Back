"""DB 접근 코드. API는 DB 타입을 모르도록 이 계층에 SQL을 모읍니다."""

import json
import sqlite3
from pathlib import Path
import os
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import HTTPException


def now():
    return datetime.now(timezone.utc).isoformat()


def row(value):
    return dict(value) if value else None


class Repository:
    def __init__(self, db):
        self.db = db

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

    def create_camera(self, owner_id, name, key_hash):
        identifier = str(uuid4())
        with self.db.connect() as c:
            c.execute(
                "INSERT INTO cameras(id,owner_id,name,key_hash,created_at) VALUES (?,?,?,?,?)",
                (identifier, owner_id, name, key_hash, now()),
            )
        return self.camera(identifier)

    def camera(self, identifier):
        with self.db.connect() as c:
            return row(
                c.execute("SELECT * FROM cameras WHERE id=?", (identifier,)).fetchone()
            )

    def camera_by_key(self, key_hash):
        with self.db.connect() as c:
            return row(
                c.execute(
                    "SELECT * FROM cameras WHERE key_hash=?", (key_hash,)
                ).fetchone()
            )

    def cameras(self, owner_id=None):
        with self.db.connect() as c:
            if owner_id:
                return [
                    dict(x)
                    for x in c.execute(
                        "SELECT * FROM cameras WHERE owner_id=? ORDER BY created_at",
                        (owner_id,),
                    )
                ]
            return [
                dict(x) for x in c.execute("SELECT * FROM cameras ORDER BY created_at")
            ]

    def away_mode(self, identifier, enabled):
        with self.db.connect() as c:
            c.execute(
                "UPDATE cameras SET away_mode=? WHERE id=?", (enabled, identifier)
            )
        return self.camera(identifier)

    def heartbeat(self, identifier):
        with self.db.connect() as c:
            c.execute(
                "UPDATE cameras SET last_seen_at=? WHERE id=?", (now(), identifier)
            )

    @staticmethod
    def notification(c, event, kind, message, eligible=False):
        c.execute(
            "INSERT INTO notifications(owner_id,event_id,camera_id,kind,message,created_at,alert_eligible) VALUES (?,?,?,?,?,?,?)",
            (
                event["owner_id"],
                event["id"],
                event["camera_id"],
                kind,
                message,
                now(),
                eligible,
            ),
        )

    def create_motion(self, camera, payload):
        # 재전송이면 기존 이벤트를 반환해 알림 중복을 방지합니다.
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            existing = c.execute(
                "SELECT id FROM events WHERE camera_id=? AND client_event_id=?",
                (camera["id"], str(payload.client_event_id)),
            ).fetchone()
            if existing:
                identifier = existing["id"]
            else:
                identifier = str(uuid4())
                away = c.execute(
                    "SELECT away_mode FROM cameras WHERE id=?", (camera["id"],)
                ).fetchone()[0]
                c.execute(
                    "INSERT INTO events(id,owner_id,camera_id,client_event_id,detected_at,created_at,away_mode_at_detection) VALUES (?,?,?,?,?,?,?)",
                    (
                        identifier,
                        camera["owner_id"],
                        camera["id"],
                        str(payload.client_event_id),
                        payload.detected_at.astimezone(timezone.utc).isoformat(),
                        now(),
                        away,
                    ),
                )
                event = dict(
                    c.execute(
                        "SELECT * FROM events WHERE id=?", (identifier,)
                    ).fetchone()
                )
                self.notification(c, event, "motion", "움직임이 감지되었습니다.")
        self.heartbeat(camera["id"])
        return self.event(identifier)

    @staticmethod
    def decode_event(value):
        if value and value["analysis"]:
            value["analysis"] = json.loads(value["analysis"])
        return value

    def event(self, identifier):
        with self.db.connect() as c:
            value = row(
                c.execute("SELECT * FROM events WHERE id=?", (identifier,)).fetchone()
            )
            if value:
                value["images"] = [
                    dict(x)
                    for x in c.execute(
                        "SELECT * FROM images WHERE event_id=? ORDER BY captured_at,id",
                        (identifier,),
                    )
                ]
        return self.decode_event(value)

    def events(self, owner_id, limit, offset, camera_id=None, status=None):
        clauses, values = ["owner_id=?"], [owner_id]
        if camera_id:
            clauses.append("camera_id=?")
            values.append(camera_id)
        if status:
            clauses.append("status=?")
            values.append(status)
        where = " AND ".join(clauses)
        with self.db.connect() as c:
            total = c.execute(
                f"SELECT count(*) FROM events WHERE {where}", values
            ).fetchone()[0]
            ids = [
                x[0]
                for x in c.execute(
                    f"SELECT id FROM events WHERE {where} ORDER BY detected_at DESC,id DESC LIMIT ? OFFSET ?",
                    (*values, limit, offset),
                )
            ]
        return {
            "total": total,
            "items": [self.event(x) for x in ids],
            "limit": limit,
            "offset": offset,
        }

    def add_analysis(self, event, payload):
        encoded = json.dumps(
            payload.model_dump(mode="json"), ensure_ascii=False, sort_keys=True
        )
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            existing = row(
                c.execute(
                    "SELECT * FROM analysis_attempts WHERE attempt_id=?",
                    (str(payload.attempt_id),),
                ).fetchone()
            )
            if existing:
                if (
                    existing["event_id"] != event["id"]
                    or existing["payload"] != encoded
                ):
                    raise HTTPException(
                        409, "attempt_id가 다른 요청에서 이미 사용되었습니다."
                    )
            else:
                current = row(
                    c.execute(
                        "SELECT * FROM events WHERE id=?", (event["id"],)
                    ).fetchone()
                )
                if current["status"] == "completed":
                    raise HTTPException(409, "분석이 완료된 이벤트입니다.")
                c.execute(
                    "INSERT INTO analysis_attempts VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        str(payload.attempt_id),
                        event["id"],
                        payload.status,
                        payload.latency_ms,
                        payload.model,
                        payload.prompt_version,
                        payload.error_code,
                        payload.error_message,
                        payload.http_status,
                        now(),
                        encoded,
                    ),
                )
                c.execute(
                    "UPDATE events SET status=?,analysis=? WHERE id=?",
                    (payload.status, encoded, event["id"]),
                )
                if payload.status == "completed":
                    eligible = bool(
                        current["away_mode_at_detection"] and payload.has_person
                    )
                    self.notification(c, event, "analysis", payload.summary, eligible)
                else:
                    self.notification(
                        c,
                        event,
                        "analysis_failed",
                        "AI 분석에 실패했습니다. 다시 분석할 수 있습니다.",
                    )
        return self.event(event["id"])

    def add_images(self, event_id, images):
        with self.db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            existing = {
                x[0]
                for x in c.execute(
                    "SELECT content_hash FROM images WHERE event_id=?", (event_id,)
                )
            }
            unique = {x["content_hash"] for x in images}
            if len(existing | unique) > 6:
                raise HTTPException(
                    400, "이벤트당 최대 6장의 이미지를 저장할 수 있습니다."
                )
            # 검증이 끝난 뒤 파일을 기록하고 DB 행을 추가합니다.
            for image in images:
                if image["content_hash"] in existing:
                    continue
                path = Path(image["path"])
                path.parent.mkdir(parents=True, exist_ok=True)
                temporary = path.with_suffix("." + str(uuid4()) + ".tmp")
                try:
                    temporary.write_bytes(image["data"])
                    os.replace(temporary, path)
                finally:
                    temporary.unlink(missing_ok=True)
                c.execute(
                    "INSERT OR IGNORE INTO images VALUES (?,?,?,?,?)",
                    (
                        image["id"],
                        event_id,
                        image["content_hash"],
                        image["captured_at"],
                        image["path"],
                    ),
                )
        return self.event(event_id)

    def image(self, identifier):
        with self.db.connect() as c:
            return row(
                c.execute(
                    "SELECT images.*,events.owner_id FROM images JOIN events ON images.event_id=events.id WHERE images.id=?",
                    (identifier,),
                ).fetchone()
            )

    def notifications(self, owner_id, limit=50, after=0, unread=False):
        with self.db.connect() as c:
            query = "SELECT * FROM notifications WHERE owner_id=? AND id>?"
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
                "SELECT count(*) FROM notifications WHERE owner_id=?", (owner_id,)
            ).fetchone()[0]
            items = [
                dict(x)
                for x in c.execute(
                    "SELECT * FROM notifications WHERE owner_id=? ORDER BY id DESC LIMIT ? OFFSET ?",
                    (owner_id, limit, offset),
                )
            ]
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    def mark_read(self, owner_id, identifier):
        with self.db.connect() as c:
            if not c.execute(
                "UPDATE notifications SET read=1 WHERE owner_id=? AND id=?",
                (owner_id, identifier),
            ).rowcount:
                raise HTTPException(404, "알림을 찾을 수 없습니다.")
            return row(
                c.execute(
                    "SELECT * FROM notifications WHERE id=?", (identifier,)
                ).fetchone()
            )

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

    def admin_page(self, table, limit, offset):
        if table not in {"analysis_attempts", "feedback"}:
            raise ValueError("invalid table")
        with self.db.connect() as c:
            where = " WHERE status='failed'" if table == "analysis_attempts" else ""
            total = c.execute(f"SELECT count(*) FROM {table}{where}").fetchone()[0]
            items = [
                dict(x)
                for x in c.execute(
                    f"SELECT * FROM {table}{where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                    (limit, offset),
                )
            ]
        for item in items:
            item.pop("payload", None)
        return {"total": total, "items": items, "limit": limit, "offset": offset}

    def stats(self, since=None, until=None):
        # 성공과 실패를 포함한 실제 호출 시도 수를 기준으로 집계합니다.
        def condition(column):
            clauses, values = [], []
            if since:
                clauses.append(column + ">=?")
                values.append(since)
            if until:
                clauses.append(column + "<?")
                values.append(until)
            return (" WHERE " + " AND ".join(clauses) if clauses else ""), values

        where, params = condition("created_at")
        with self.db.connect() as c:
            attempts = [
                dict(x)
                for x in c.execute(
                    "SELECT status,latency_ms,created_at FROM analysis_attempts"
                    + where,
                    params,
                )
            ]
            ewhere, eparams = condition("detected_at")
            events = [
                dict(x)
                for x in c.execute(
                    "SELECT status,analysis FROM events" + ewhere, eparams
                )
            ]
            cameras = c.execute("SELECT count(*) FROM cameras").fetchone()[0]
        latencies = sorted(x["latency_ms"] for x in attempts)
        success = sum(x["status"] == "completed" for x in attempts)
        failed = len(attempts) - success
        person = sum(
            bool(json.loads(x["analysis"]).get("has_person"))
            for x in events
            if x["status"] == "completed"
        )
        hourly = {}
        for x in attempts:
            hour = x["created_at"][:13] + ":00:00+00:00"
            bucket = hourly.setdefault(hour, {"hour": hour, "calls": 0, "failed": 0})
            bucket["calls"] += 1
            bucket["failed"] += int(x["status"] == "failed")
        return {
            "event_count": len(events),
            "person_event_count": person,
            "camera_count": cameras,
            "attempt_count": len(attempts),
            "completed_attempt_count": success,
            "failed_attempt_count": failed,
            "success_rate": success / len(attempts) if attempts else None,
            "failure_rate": failed / len(attempts) if attempts else None,
            "average_latency_ms": sum(latencies) / len(latencies)
            if latencies
            else None,
            "p95_latency_ms": latencies[
                max(0, __import__("math").ceil(len(latencies) * 0.95) - 1)
            ]
            if latencies
            else None,
            "hourly": list(sorted(hourly.values(), key=lambda x: x["hour"])),
        }
