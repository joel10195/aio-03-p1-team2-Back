"""웹 기능과 제거된 카메라·분석 API의 경계를 검증합니다."""

from datetime import datetime, timezone
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from backend.main import create_app
from backend.config import Settings
from backend.auth import password_hash


@pytest.fixture
def client(tmp_path):
    with TestClient(
        create_app(Settings(data_dir=tmp_path, jwt_secret="test-" + "x" * 40))
    ) as c:
        yield c


def login(c, name="user1", role="user"):
    c.app.state.repo.create_user(name, password_hash("password1234"), role)
    r = c.post("/api/auth/login", json={"username": name, "password": "password1234"})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def seed_event(c, headers):
    # 다른 담당 모듈이 DB에 저장한 기존 이벤트를 재현합니다.
    owner = c.get("/api/auth/me", headers=headers).json()["id"]
    event_id, camera_id = str(uuid4()), str(uuid4())
    stamp = datetime.now(timezone.utc).isoformat()
    with c.app.state.repo.db.connect() as db:
        db.execute(
            "INSERT INTO cameras(id,owner_id,name,key_hash,created_at) VALUES (?,?,?,?,?)",
            (camera_id, owner, "external camera", str(uuid4()), stamp),
        )
        db.execute(
            "INSERT INTO events(id,owner_id,camera_id,client_event_id,detected_at,created_at,away_mode_at_detection) VALUES (?,?,?,?,?,?,?)",
            (event_id, owner, camera_id, str(uuid4()), stamp, stamp, False),
        )
        ids = {}
        for kind in ("motion", "analysis", "analysis_failed"):
            cursor = db.execute(
                "INSERT INTO notifications(owner_id,event_id,camera_id,kind,message,created_at) VALUES (?,?,?,?,?,?)",
                (owner, event_id, camera_id, kind, kind, stamp),
            )
            ids[kind] = cursor.lastrowid
    return event_id, ids


def test_register_login_permissions(client):
    c = client
    assert c.get("/api/notifications").status_code == 401
    payload = {"username": "registered", "password": "password1234"}
    assert c.post("/api/auth/register", json=payload).json()["role"] == "user"
    assert c.post("/api/auth/register", json=payload).status_code == 409
    assert c.post("/api/auth/register", json={**payload, "role": "admin"}).status_code == 422
    assert c.post("/api/auth/login", json={**payload, "password": "wrong"}).status_code == 401
    token = c.post("/api/auth/login", json=payload).json()["access_token"]
    assert c.get("/api/auth/me", headers={"Authorization": "Bearer " + token}).json()["role"] == "user"


def test_feedback_upsert_and_admin_permissions(client):
    c = client
    h = login(c)
    event_id, _ = seed_event(c, h)
    url = f"/api/events/{event_id}/feedback"
    first = c.post(url, headers=h, json={"rating": "good"}).json()
    second = c.post(url, headers=h, json={"rating": "bad", "comment": "수정"}).json()
    assert first["id"] == second["id"]
    assert second["rating"] == "bad" and second["comment"] == "수정"
    assert c.get("/api/admin/feedback").status_code == 401
    assert c.get("/api/admin/feedback", headers=h).status_code == 403
    admin = login(c, "admin1", "admin")
    page = c.get("/api/admin/feedback", headers=admin).json()
    assert page["total"] == 1 and page["items"][0]["id"] == first["id"]


def test_feedback_ownership_and_validation(client):
    c = client
    h, other = login(c), login(c, "user2")
    event_id, _ = seed_event(c, h)
    url = f"/api/events/{event_id}/feedback"
    assert c.post(url, json={"rating": "good"}).status_code == 401
    assert c.post(url, headers=other, json={"rating": "good"}).status_code == 404
    assert c.post(f"/api/events/{uuid4()}/feedback", headers=h, json={"rating": "good"}).status_code == 404
    assert c.post(url, headers=h, json={"rating": "unknown"}).status_code == 422
    assert c.post(url, headers=h, json={"rating": "good", "role": "admin"}).status_code == 422


def test_notifications_hide_analysis_and_enforce_ownership(client):
    c = client
    h, other = login(c), login(c, "user2")
    _, ids = seed_event(c, h)
    page = c.get("/api/notifications", headers=h).json()
    assert page["total"] == 1
    assert [item["kind"] for item in page["items"]] == ["motion"]
    assert "alert_eligible" not in page["items"][0]
    assert c.get("/api/notifications", headers=other).json()["total"] == 0
    notice_url = f"/api/notifications/{ids['motion']}/read"
    assert c.patch(notice_url, headers=other).status_code == 404
    assert c.patch(notice_url, headers=h).json()["read"] is True
    assert c.patch(f"/api/notifications/{ids['analysis']}/read", headers=h).status_code == 404
    assert c.app.state.repo.notifications_repo.notifications(c.get("/api/auth/me", headers=h).json()["id"], after=ids["motion"]) == []


def test_validation_paging_cors(client):
    c = client
    h = login(c)
    for _ in range(3):
        seed_event(c, h)
    assert c.get("/api/notifications?limit=0", headers=h).status_code == 422
    page = c.get("/api/notifications?limit=2&offset=1", headers=h).json()
    assert page["total"] == 3 and len(page["items"]) == 2
    assert c.get("/api/notifications/stream", headers={**h, "Last-Event-ID": "bad"}).status_code == 400
    r = c.options(
        "/api/notifications",
        headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "Authorization"},
    )
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert c.options(
        "/api/notifications",
        headers={"Origin": "https://unknown.example", "Access-Control-Request-Method": "GET"},
    ).status_code == 400


def test_removed_features_are_not_registered(client):
    paths = set(client.app.openapi()["paths"])
    assert paths == {
        "/health", "/api/auth/register", "/api/auth/login", "/api/auth/me",
        "/api/notifications", "/api/notifications/stream",
        "/api/notifications/{notification_id}/read",
        "/api/events/{event_id}/feedback", "/api/admin/feedback",
    }
    event_id, camera_id = str(uuid4()), str(uuid4())
    for method, url in (
        ("GET", "/api/cameras"), ("POST", "/api/cameras"),
        ("POST", f"/api/cameras/{camera_id}/heartbeat"),
        ("POST", f"/api/cameras/{camera_id}/frames"),
        ("GET", f"/api/cameras/{camera_id}/stream"),
        ("POST", "/api/events/motion"), ("GET", "/api/events"),
        ("GET", f"/api/events/{event_id}"),
        ("POST", f"/api/events/{event_id}/analysis"),
        ("POST", f"/api/events/{event_id}/images"),
        ("GET", f"/api/images/{uuid4()}"),
        ("GET", "/api/admin/cameras"), ("GET", "/api/admin/stats"),
        ("GET", "/api/admin/latency"), ("GET", "/api/admin/logs"),
    ):
        assert client.request(method, url).status_code == 404
    assert not hasattr(client.app.state, "frames")


def test_restart_persistence(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path))) as c:
        h = login(c)
        event_id, _ = seed_event(c, h)
        assert c.post(f"/api/events/{event_id}/feedback", headers=h, json={"rating": "good"}).status_code == 200
    with TestClient(create_app(Settings(data_dir=tmp_path))) as c:
        assert c.get("/api/auth/me", headers=h).status_code == 200
        assert c.get("/api/notifications", headers=h).json()["total"] == 1
        assert c.post(f"/api/events/{event_id}/feedback", headers=h, json={"rating": "bad"}).status_code == 200
