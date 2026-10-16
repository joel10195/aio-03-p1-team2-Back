"""실제 HTTP의 SSE 재접속과 Supabase Auth 사용자 분리. DB는 호출하지 않습니다."""

import socket
import threading
import time

import httpx
import uvicorn


def test_real_http_sse_reconnect(api_environment):
    env = api_environment
    headers, owner = env.headers()
    other_headers, other = env.headers(seconds=1)
    notices = [
        {"id": i, "event_id": "event", "camera_id": "camera", "kind": "motion",
         "message": "motion", "created_at": "2026-01-01T00:00:00Z", "read": False}
        for i in (1, 2)
    ]

    def notifications(user_id, limit, after):
        assert user_id in {owner, other}
        return [item for item in notices if item["id"] > after][:limit] if user_id == owner else []

    repo = env.app.state.repo.notifications_repo
    repo.notifications.side_effect = notifications
    # 미리 바인딩한 소켓을 전달해 포트 확보와 서버 시작 사이의 경쟁을 피합니다.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        server = uvicorn.Server(uvicorn.Config(env.app, log_level="error", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 5
            while not server.started:
                assert thread.is_alive() and time.monotonic() < deadline, "server startup failed"
                time.sleep(0.01)
            with httpx.Client(base_url=f"http://127.0.0.1:{sock.getsockname()[1]}", timeout=3, trust_env=False) as client:
                assert client.get("/api/notifications/stream").status_code == 401

                def receive(auth, cursor=None):
                    request_headers = {**auth, **({"Last-Event-ID": str(cursor)} if cursor else {})}
                    with client.stream("GET", "/api/notifications/stream", headers=request_headers) as response:
                        assert response.status_code == 200
                        assert response.headers["content-type"].startswith("text/event-stream")
                        for line in response.iter_lines():
                            if line.startswith("id:"):
                                return int(line[3:])
                    raise AssertionError("notification not received")

                assert receive(headers) == 1
                assert receive(headers, cursor=1) == 2
                with client.stream("GET", "/api/notifications/stream", headers=other_headers) as response:
                    lines = list(response.iter_lines())
                    assert lines[0] == ": connected"
                    assert not any(line.startswith("id:") for line in lines)
                assert client.get("/api/notifications/stream", headers={"Authorization": "Bearer invalid"}).status_code == 401
                assert any(call.args[0] == other for call in repo.notifications.call_args_list)
                assert all(call.args[0] == owner for call in repo.notifications.call_args_list if call.args[2] == 1)
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            assert not thread.is_alive(), "SSE server did not shut down"
