"""실제 Uvicorn HTTP 연결에서 움직임 알림 SSE 재접속을 검사합니다."""

import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from uuid import uuid4
import httpx
from backend.database import Database


def test_real_http_sse_reconnect(tmp_path, monkeypatch):
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {
        **os.environ,
        "DATA_DIR": str(tmp_path),
        "AUTH_PROVIDER": "local",
        "JWT_SECRET": "test-stream-" + "x" * 40,
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    process = subprocess.Popen(
        [sys.executable, "-B", "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(port), "--no-access-log"],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=5) as c:
            for _ in range(80):
                try:
                    if c.get("/health").status_code == 200:
                        break
                except httpx.RequestError:
                    pass
                if process.poll() is not None:
                    raise AssertionError(process.stderr.read().decode())
                time.sleep(0.1)
            else:
                raise AssertionError("server startup timeout")
            payload = {"username": "live_user", "password": "password1234"}
            assert c.post("/api/auth/register", json=payload).status_code == 201
            token = c.post("/api/auth/login", json=payload).json()["access_token"]
            h = {"Authorization": "Bearer " + token}
            owner_id = c.get("/api/auth/me", headers=h).json()["id"]
            db = Database(tmp_path / "notecam.sqlite3")
            stamp = datetime.now(timezone.utc).isoformat()
            camera_id, event_id = str(uuid4()), str(uuid4())
            with db.connect() as connection:
                connection.execute(
                    "INSERT INTO cameras(id,owner_id,name,key_hash,created_at) VALUES (?,?,?,?,?)",
                    (camera_id, owner_id, "external camera", str(uuid4()), stamp),
                )
                connection.execute(
                    "INSERT INTO events(id,owner_id,camera_id,client_event_id,detected_at,created_at,away_mode_at_detection) VALUES (?,?,?,?,?,?,?)",
                    (event_id, owner_id, camera_id, str(uuid4()), stamp, stamp, False),
                )

            def add_notice(kind):
                with db.connect() as connection:
                    return connection.execute(
                        "INSERT INTO notifications(owner_id,event_id,camera_id,kind,message,created_at) VALUES (?,?,?,?,?,?)",
                        (owner_id, event_id, camera_id, kind, kind, stamp),
                    ).lastrowid

            def receive_notice(headers):
                with c.stream("GET", "/api/notifications/stream", headers=headers) as response:
                    assert response.status_code == 200
                    assert response.headers["content-type"].startswith("text/event-stream")
                    cursor = None
                    for line in response.iter_lines():
                        if line.startswith("id:"):
                            cursor = int(line[3:])
                        if line.startswith("data:"):
                            assert '"kind": "motion"' in line
                            return cursor
                raise AssertionError("notification not received")

            first = add_notice("motion")
            assert receive_notice(h) == first
            add_notice("analysis")
            second = add_notice("motion")
            assert receive_notice({**h, "Last-Event-ID": str(first)}) == second
            assert c.get("/api/notifications", headers=h).json()["total"] == 2
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        if process.stderr:
            process.stderr.close()
