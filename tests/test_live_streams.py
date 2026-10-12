"""실제 Uvicorn HTTP 연결에서 SSE 재접속과 MJPEG를 검사합니다."""

import io
import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from uuid import uuid4
import httpx
from PIL import Image


def test_real_http_sse_and_mjpeg(tmp_path, monkeypatch):
    # 테스트 대상은 로컬 서버입니다. 실행 환경의 외부 프록시는 사용하지 않습니다.
    for name in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    ):
        monkeypatch.delenv(name, raising=False)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = {
        **os.environ,
        "DATA_DIR": str(tmp_path),
        "AUTH_PROVIDER": "local",
        "JWT_SECRET": "test-stream-" + "x" * 40,
    }
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--no-access-log",
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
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
            assert (
                c.post(
                    "/api/auth/register",
                    json={"username": "live_user", "password": "password1234"},
                ).status_code
                == 201
            )
            token = c.post(
                "/api/auth/login",
                json={"username": "live_user", "password": "password1234"},
            ).json()["access_token"]
            h = {"Authorization": "Bearer " + token}
            cam = c.post("/api/cameras", headers=h, json={"name": "live camera"}).json()
            key = {"X-Camera-Key": cam["camera_key"]}

            def send_motion():
                r = c.post(
                    "/api/events/motion",
                    headers=key,
                    json={
                        "camera_id": cam["id"],
                        "client_event_id": str(uuid4()),
                        "detected_at": datetime.now(timezone.utc).isoformat(),
                    },
                )
                assert r.status_code == 201, r.text
                return r.json()

            send_motion()
            with c.stream("GET", "/api/notifications/stream", headers=h) as response:
                assert response.status_code == 200
                assert response.headers["content-type"].startswith("text/event-stream")
                lines = response.iter_lines()
                cursor = None
                for line in lines:
                    if line.startswith("id:"):
                        cursor = int(line[3:])
                    if line.startswith("data:"):
                        assert "motion" in line
                        break
                assert cursor is not None
            send_motion()
            with c.stream(
                "GET", f"/api/notifications/stream?after={cursor}", headers=h
            ) as response:
                for line in response.iter_lines():
                    if line.startswith("id:"):
                        assert int(line[3:]) > cursor
                        break
            data = io.BytesIO()
            Image.new("RGB", (80, 60), "green").save(data, "JPEG")
            assert (
                c.post(
                    f"/api/cameras/{cam['id']}/frames",
                    headers=key,
                    files={"file": ("f.jpg", data.getvalue(), "image/jpeg")},
                ).status_code
                == 200
            )
            ticket = c.post(
                f"/api/cameras/{cam['id']}/stream-ticket", headers=h
            ).json()["url"]
            with c.stream("GET", ticket) as response:
                assert response.status_code == 200
                assert response.headers["content-type"].startswith(
                    "multipart/x-mixed-replace"
                )
                first = next(response.iter_bytes())
                assert (
                    b"--frame\r\n" in first
                    and b"Content-Type: image/jpeg" in first
                    and b"\xff\xd8" in first
                )
            # 모의 송신 스크립트도 실제 서버에 연결하여 이미지+실패+성공 흐름을 검증합니다.
            from scripts import simulate_camera

            monkeypatch.setattr(simulate_camera, "getpass", lambda _: "password1234")
            monkeypatch.setattr(
                sys,
                "argv",
                [
                    "simulate_camera",
                    "--base-url",
                    f"http://127.0.0.1:{port}",
                    "--username",
                    "sim_user",
                    "--register",
                    "--stream-seconds",
                    "0",
                ],
            )
            simulate_camera.main()
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        if process.stderr:
            process.stderr.close()
