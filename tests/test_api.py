"""Supabase 인증과 웹 라우터 계약. 미전환 저장소의 SQL은 검사하지 않습니다."""

from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient


def notice(identifier=1):
    return {
        "id": identifier, "event_id": str(uuid4()), "camera_id": str(uuid4()),
        "kind": "motion", "message": "motion", "created_at": "2026-01-01T00:00:00Z", "read": False,
    }


def test_supabase_login_and_permissions(client, api_environment):
    c, env = client, api_environment
    assert c.get("/api/notifications").status_code == 401
    payload = {"email": "invalid", "password": "password1234"}
    assert c.post("/api/auth/login", json=payload).status_code == 422
    headers, owner = env.headers()
    assert c.get("/api/auth/me", headers=headers).json() == {"id": owner, "role": "user"}
    assert c.get("/api/auth/me", headers={"Authorization": "Bearer invalid"}).status_code == 401


def test_feedback_and_admin_permissions(client, api_environment):
    c, env = client, api_environment
    headers, owner = env.headers()
    event_id = str(uuid4())
    event = {"id": event_id, "owner_id": owner}
    env.app.state.repo.events_repo.event.return_value = event
    response = {
        "id": str(uuid4()), "event_id": event_id, "owner_id": owner,
        "rating": "good", "comment": "", "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z",
    }
    repo = env.app.state.repo.feedback_repo
    repo.feedback.return_value = response
    result = c.post(f"/api/events/{event_id}/feedback", headers=headers, json={"rating": "good"})
    assert result.status_code == 200 and result.json()["id"] == response["id"]
    args = repo.feedback.call_args.args
    assert args[:2] == (event, owner) and args[2].rating == "good"
    assert c.get("/api/admin/feedback").status_code == 401
    assert c.get("/api/admin/feedback", headers=headers).status_code == 403
    admin, _ = env.headers(role="admin")
    env.app.state.repo.admin_repo.feedback_page.return_value = {"total": 1, "items": [response]}
    assert c.get("/api/admin/feedback", headers=admin).json()["total"] == 1
    env.app.state.repo.admin_repo.feedback_page.assert_called_once_with(20, 0)


def test_feedback_ownership_and_validation(client, api_environment):
    c, env = client, api_environment
    headers, owner = env.headers()
    other, _ = env.headers()
    event_id = str(uuid4())
    repo = env.app.state.repo
    repo.events_repo.event.return_value = {"id": event_id, "owner_id": owner}
    url = f"/api/events/{event_id}/feedback"
    assert c.post(url, json={"rating": "good"}).status_code == 401
    assert c.post(url, headers=other, json={"rating": "good"}).status_code == 404
    for payload in ({"rating": "unknown"}, {"rating": "good", "role": "admin"}):
        assert c.post(url, headers=headers, json=payload).status_code == 422
    repo.events_repo.event.return_value = None
    assert c.post(url, headers=headers, json={"rating": "good"}).status_code == 404
    repo.feedback_repo.feedback.assert_not_called()


def test_notifications_forward_verified_owner(client, api_environment):
    c, env = client, api_environment
    headers, owner = env.headers()
    repo = env.app.state.repo.notifications_repo
    item = notice()
    repo.notifications_latest.return_value = {"total": 1, "items": [item]}
    result = c.get("/api/notifications?limit=2&offset=1", headers=headers)
    assert result.status_code == 200 and result.json()["items"][0]["kind"] == "motion"
    repo.notifications_latest.assert_called_once_with(owner, 2, 1)
    repo.mark_read.return_value = {**item, "read": True}
    assert c.patch("/api/notifications/1/read", headers=headers).json()["read"] is True
    repo.mark_read.assert_called_once_with(owner, 1)
    repo.mark_read.side_effect = HTTPException(404, "not found")
    assert c.patch("/api/notifications/2/read", headers=headers).status_code == 404


def test_validation_paging_cors(client, api_environment):
    c = client
    headers, _ = api_environment.headers()
    assert c.get("/api/notifications?limit=0", headers=headers).status_code == 422
    assert c.get("/api/notifications/stream", headers={**headers, "Last-Event-ID": "bad"}).status_code == 400
    response = c.options("/api/notifications", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "Authorization",
    })
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert c.options("/api/notifications", headers={
        "Origin": "https://unknown.example", "Access-Control-Request-Method": "GET",
    }).status_code == 400


def test_removed_features_are_not_registered(client):
    paths = {path for path in client.app.openapi()["paths"] if not path.startswith("/api/motion/")}
    assert paths == {
        "/health", "/api/auth/register", "/api/auth/login", "/api/auth/me",
        "/api/notifications", "/api/notifications/stream", "/api/notifications/{notification_id}/read",
        "/api/events/{event_id}/feedback", "/api/admin/feedback",
    }
    event_id, camera_id = str(uuid4()), str(uuid4())
    for method, url in (
        ("GET", "/api/cameras"), ("POST", "/api/cameras"),
        ("POST", f"/api/cameras/{camera_id}/heartbeat"), ("POST", f"/api/cameras/{camera_id}/frames"),
        ("GET", f"/api/cameras/{camera_id}/stream"), ("POST", "/api/events/motion"), ("GET", "/api/events"),
        ("GET", f"/api/events/{event_id}"), ("POST", f"/api/events/{event_id}/analysis"),
        ("POST", f"/api/events/{event_id}/images"), ("GET", f"/api/images/{uuid4()}"),
        *(("GET", "/api/admin/" + name) for name in ("cameras", "stats", "latency", "logs")),
    ):
        assert client.request(method, url).status_code == 404
    assert not hasattr(client.app.state, "frames")


def test_supabase_token_survives_app_restart(api_environment):
    env = api_environment
    headers, owner = env.headers()
    for _ in range(2):
        with TestClient(env.app) as client:
            assert client.get("/api/auth/me", headers=headers).json()["id"] == owner
    assert len(env.seen) == 2  # 재시작 후에도 Supabase Auth에 확인합니다.
