import io
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import uuid4
import pytest
from PIL import Image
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


def camera(c, h):
    r = c.post("/api/cameras", headers=h, json={"name": "거실"})
    assert r.status_code == 201, r.text
    return r.json(), {"X-Camera-Key": r.json()["camera_key"]}


def motion(c, cam, key, identifier=None):
    r = c.post(
        "/api/events/motion",
        headers=key,
        json={
            "camera_id": cam["id"],
            "client_event_id": identifier or str(uuid4()),
            "detected_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def analysis(status="completed", **changes):
    d = {"attempt_id": str(uuid4()), "status": status, "latency_ms": 2400}
    d.update(
        {
            "has_person": True,
            "risk_level": "caution",
            "summary": "사람이 이동 중입니다.",
        }
        if status == "completed"
        else {
            "error_code": "rate_limit",
            "error_message": "호출 제한",
            "http_status": 429,
        }
    )
    return {**d, **changes}


def jpeg(color="blue"):
    out = io.BytesIO()
    Image.new("RGB", (80, 60), color).save(out, "JPEG")
    return out.getvalue()


def test_register_login_permissions(client):
    c = client
    assert c.get("/api/cameras").status_code == 401
    payload = {"username": "registered", "password": "password1234"}
    assert c.post("/api/auth/register", json=payload).json()["role"] == "user"
    assert c.post("/api/auth/register", json=payload).status_code == 409
    assert (
        c.post("/api/auth/register", json={**payload, "role": "admin"}).status_code
        == 422
    )
    assert (
        c.post("/api/auth/login", json={**payload, "password": "wrong"}).status_code
        == 401
    )


def test_motion_analysis_feedback(client):
    c = client
    h = login(c)
    cam, key = camera(c, h)
    c.patch(f"/api/cameras/{cam['id']}/away-mode", headers=h, json={"away_mode": True})
    e = motion(c, cam, key)
    assert e["away_mode_at_detection"] is True
    c.patch(f"/api/cameras/{cam['id']}/away-mode", headers=h, json={"away_mode": False})
    p = analysis()
    url = f"/api/events/{e['id']}/analysis"
    assert c.post(url, headers=key, json=p).status_code == 200
    assert c.post(url, headers=key, json=p).status_code == 200
    assert c.post(url, headers=key, json=analysis()).status_code == 409
    notices = c.get("/api/notifications", headers=h).json()["items"]
    assert (
        len(notices) == 2
        and notices[0]["alert_eligible"] is True
        and notices[1]["alert_eligible"] is False
    )
    assert (
        c.patch(f"/api/notifications/{notices[0]['id']}/read", headers=h).json()["read"]
        is True
    )
    for rating in ["good", "bad"]:
        assert (
            c.post(
                f"/api/events/{e['id']}/feedback", headers=h, json={"rating": rating}
            ).status_code
            == 200
        )
    admin = login(c, "admin1", "admin")
    assert c.get("/api/admin/feedback", headers=admin).json()["total"] == 1
    stats = c.get("/api/admin/stats", headers=admin).json()
    assert (
        stats["attempt_count"] == 1
        and stats["success_rate"] == 1
        and stats["person_event_count"] == 1
    )


def test_ownership(client):
    c = client
    h = login(c)
    other = login(c, "user2")
    admin = login(c, "admin1", "admin")
    cam, key = camera(c, h)
    cam2, key2 = camera(c, other)
    e = motion(c, cam, key)
    for token in [other, admin]:
        assert c.get(f"/api/events/{e['id']}", headers=token).status_code == 404
    assert c.get("/api/events", headers=other).json()["total"] == 0
    assert c.get("/api/admin/stats", headers=h).status_code == 403
    assert (
        c.post(
            f"/api/events/{e['id']}/analysis", headers=key2, json=analysis()
        ).status_code
        == 404
    )
    assert (
        c.post(f"/api/cameras/{cam['id']}/stream-ticket", headers=other).status_code
        == 404
    )
    assert c.post("/api/events/motion", json={}).status_code == 401
    assert "key_hash" not in c.get("/api/admin/cameras", headers=admin).text
    assert "camera_key" not in c.get("/api/cameras", headers=h).text


def test_failed_retry_metrics(client):
    c = client
    h = login(c)
    admin = login(c, "admin1", "admin")
    cam, key = camera(c, h)
    e = motion(c, cam, key)
    p = analysis("failed", latency_ms=1000)
    url = f"/api/events/{e['id']}/analysis"
    assert c.post(url, headers=key, json=p).status_code == 200
    assert c.post(url, headers=key, json=p).status_code == 200
    assert c.post(url, headers=key, json={**p, "latency_ms": 1001}).status_code == 409
    assert c.post(url, headers=key, json=analysis(latency_ms=3000)).status_code == 200
    s = c.get("/api/admin/stats", headers=admin).json()
    assert (
        s["attempt_count"] == 2
        and s["failure_rate"] == 0.5
        and s["average_latency_ms"] == 2000
        and s["p95_latency_ms"] == 3000
    )
    assert (
        c.get("/api/admin/logs", headers=admin).json()["items"][0]["http_status"] == 429
    )
    e2 = motion(c, cam, key)
    assert (
        c.post(f"/api/events/{e2['id']}/analysis", headers=key, json=p).status_code
        == 409
    )


def test_concurrent_motion_dedup(client):
    c = client
    h = login(c)
    cam, key = camera(c, h)
    identifier = str(uuid4())
    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda _: motion(c, cam, key, identifier), range(6)))
    assert len({x["id"] for x in results}) == 1
    assert c.get("/api/notifications", headers=h).json()["total"] == 1


def test_images(client):
    c = client
    h = login(c)
    other = login(c, "user2")
    cam, key = camera(c, h)
    e = motion(c, cam, key)

    def upload(data):
        return c.post(
            f"/api/events/{e['id']}/images",
            headers=key,
            files=[("files", ("x.jpg", data, "image/jpeg"))],
            data={"captured_at": datetime.now(timezone.utc).isoformat()},
        )

    assert upload(b"not image").status_code == 400
    assert upload(b"x" * (5 * 1024 * 1024 + 1)).status_code == 413
    r = upload(jpeg())
    assert r.status_code == 201, r.text
    img = r.json()["images"][0]
    assert "path" not in img
    assert c.get(img["url"], headers=h).status_code == 200
    assert c.get(img["url"], headers=other).status_code == 404
    assert c.get(img["url"]).status_code == 401
    assert len(upload(jpeg()).json()["images"]) == 1
    for color in ["red", "green", "yellow", "white", "black"]:
        assert upload(jpeg(color)).status_code == 201
    assert upload(jpeg("purple")).status_code == 400


def test_stream_auth_frames(client):
    c = client
    h = login(c)
    cam, key = camera(c, h)
    cam2, key2 = camera(c, h)
    ticket = c.post(f"/api/cameras/{cam['id']}/stream-ticket", headers=h).json()["url"]
    assert c.get(ticket).status_code == 503
    assert (
        c.post(
            f"/api/cameras/{cam['id']}/frames",
            headers=key,
            files={"file": ("x.jpg", jpeg(), "image/jpeg")},
        ).status_code
        == 200
    )
    assert c.app.state.frames.get(cam["id"], 10)[0].startswith(b"\xff\xd8")
    assert c.get(ticket.replace(cam["id"], cam2["id"])).status_code == 404
    assert c.get(f"/api/cameras/{cam['id']}/stream?ticket=bad").status_code == 401
    assert c.get("/api/cameras", headers=h).json()[0]["online"] is True
    assert not list(c.app.state.settings.data_dir.glob("images/*"))


def test_validation_paging_cors(client):
    c = client
    h = login(c)
    cam, key = camera(c, h)
    e = motion(c, cam, key)
    assert c.get("/api/events?limit=0", headers=h).status_code == 422
    assert c.get("/api/events?status=unknown", headers=h).status_code == 422
    p = analysis()
    p.pop("summary")
    assert (
        c.post(f"/api/events/{e['id']}/analysis", headers=key, json=p).status_code
        == 422
    )
    for _ in range(2):
        motion(c, cam, key)
    page = c.get("/api/events?limit=2&offset=1", headers=h).json()
    assert page["total"] == 3 and len(page["items"]) == 2
    r = c.options(
        "/api/events",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        },
    )
    assert (
        r.status_code == 200
        and r.headers["access-control-allow-origin"] == "http://localhost:5173"
    )
    assert (
        c.options(
            "/api/events",
            headers={
                "Origin": "https://unknown.example",
                "Access-Control-Request-Method": "GET",
            },
        ).status_code
        == 400
    )


def test_restart_persistence(tmp_path):
    with TestClient(create_app(Settings(data_dir=tmp_path))) as c:
        h = login(c)
        cam, key = camera(c, h)
        e = motion(c, cam, key)
    with TestClient(create_app(Settings(data_dir=tmp_path))) as c:
        assert c.get(f"/api/events/{e['id']}", headers=h).status_code == 200
        assert c.get("/api/notifications", headers=h).json()["total"] == 1
