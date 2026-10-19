"""Supabase HTTP 경계에서 프로필 권한·소유권·피드백·관리자 요청을 검증합니다."""
import json
from uuid import uuid4

import httpx
import pytest


def feedback(owner, **changes):
    return {
        "id": 1, "user_id": owner, "title": "제목", "kind": "false_negative",
        "content": "내용", "status": "pending", "admin_note": None, "deleted_at": None,
        "created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z",
        **changes,
    }


def test_profile_is_authoritative_and_inactive_users_are_blocked(client, api_environment):
    env = api_environment
    headers, owner = env.headers(role="admin")
    env.profiles[owner]["role"] = "user"
    assert client.get("/api/auth/me", headers=headers).json() == {"id": owner, "role": "user"}
    assert client.get("/api/admin/users", headers=headers).status_code == 403
    env.profiles[owner]["status"] = "inactive"
    assert client.get("/api/users/me", headers=headers).status_code == 403
    assert client.get("/api/feedback", headers=headers).status_code == 403
    assert client.get("/api/users/me").status_code == 401


def test_missing_profile_is_created_without_copying_metadata_role(client, api_environment):
    env = api_environment
    headers, owner = env.headers(role="admin")
    del env.profiles[owner]
    response = client.get("/api/users/me", headers=headers)
    assert response.status_code == 200 and response.json()["role"] == "user"
    inserts = [r for r in env.seen if r.method == "POST" and r.url.path.endswith("/profiles")]
    assert len(inserts) == 1 and json.loads(inserts[0].content) == {"id": owner}
    assert "resolution=ignore-duplicates" in inserts[0].headers["prefer"]


def test_profile_update_and_protected_fields(client, api_environment):
    env = api_environment
    headers, owner = env.headers()
    env.users[headers["Authorization"]]["email"] = "member@example.com"
    response = client.patch("/api/users/me", headers=headers, json={"display_name": "새 이름"})
    assert response.status_code == 200
    assert response.json()["display_name"] == "새 이름"
    assert response.json()["email"] == "member@example.com"
    for payload in ({"display_name": ""}, {"display_name": "이름", "role": "admin"}, {"status": "active"}):
        assert client.patch("/api/users/me", headers=headers, json=payload).status_code == 422
    assert env.profiles[owner]["role"] == "user"


def test_feedback_create_uses_verified_owner(client, api_environment):
    env = api_environment
    headers, owner = env.headers()

    def handle(request):
        assert request.method == "POST" and request.url.path == "/rest/v1/feedback"
        assert json.loads(request.content) == {
            "title": "제목", "kind": "false_negative", "content": "내용", "user_id": owner,
        }
        return httpx.Response(201, json=[feedback(owner)])

    env.rest_handler.append(handle)
    response = client.post("/api/feedback", headers=headers, json={"title": "제목", "kind": "false_negative", "content": "내용"})
    assert response.status_code == 201 and response.json()["id"] == 1


@pytest.mark.parametrize("method,payload", [("GET", None), ("PATCH", {"content": "수정"}), ("DELETE", None)])
def test_feedback_owner_and_deleted_filters_are_sent_to_database(client, api_environment, method, payload):
    env = api_environment
    headers, owner = env.headers()

    def handle(request):
        assert request.url.params["user_id"] == "eq." + owner
        assert request.url.params["id"] == "eq.42"
        assert request.url.params["deleted_at"] == "is.null"
        return httpx.Response(200, json=[])

    env.rest_handler.append(handle)
    assert client.request(method, "/api/feedback/42", headers=headers, json=payload).status_code == 404


def test_feedback_soft_delete(client, api_environment):
    env = api_environment
    headers, owner = env.headers()

    def handle(request):
        assert request.method == "PATCH"
        body = json.loads(request.content)
        assert body["deleted_at"] and body["updated_at"]
        assert set(body) == {"deleted_at", "updated_at"}
        return httpx.Response(200, json=[feedback(owner, **body)])

    env.rest_handler.append(handle)
    response = client.delete("/api/feedback/1", headers=headers)
    assert response.status_code == 204 and not response.content


def test_feedback_list_filters_and_paging(client, api_environment):
    env = api_environment
    headers, owner = env.headers()

    def handle(request):
        assert request.url.params["user_id"] == "eq." + owner
        assert request.url.params["status"] == "eq.pending"
        assert request.url.params["kind"] == "eq.false_negative"
        assert request.url.params["offset"] == "1" and request.url.params["limit"] == "2"
        return httpx.Response(200, json=[feedback(owner)], headers={"Content-Range": "1-1/3"})

    env.rest_handler.append(handle)
    response = client.get("/api/feedback?limit=2&offset=1&status=pending&kind=false_negative", headers=headers)
    assert response.status_code == 200
    assert response.json()["total"] == 3


@pytest.mark.parametrize("payload", [
    {"title": "제목", "kind": "false_positive", "content": "내용", "user_id": str(uuid4())},
    {"title": "제목", "kind": "false_positive", "content": "내용", "status": "resolved"},
    {"title": " ", "kind": "suggestion", "content": "내용"},
    {"title": "제목", "kind": "wrong", "content": "내용"},
])
def test_feedback_rejects_invalid_or_privileged_fields(client, api_environment, payload):
    headers, _ = api_environment.headers()
    assert client.post("/api/feedback", headers=headers, json=payload).status_code == 422
    assert not [r for r in api_environment.seen if r.url.path.endswith("/feedback")]


@pytest.mark.parametrize("payload", [{}, {"content": None}, {"status": "resolved"}, {"admin_note": "수정"}])
def test_feedback_patch_rejects_empty_null_and_admin_fields(client, api_environment, payload):
    headers, _ = api_environment.headers()
    assert client.patch("/api/feedback/1", headers=headers, json=payload).status_code == 422


def test_admin_changes_use_transactional_rpc_with_verified_actor(client, api_environment):
    env = api_environment
    headers, owner = env.headers(role="admin")

    def handle(request):
        assert request.url.path == "/rest/v1/rpc/web_admin_change"
        assert json.loads(request.content) == {
            "p_actor_id": owner, "p_target_type": "feedback", "p_target_id": "1",
            "p_changes": {"status": "resolved", "admin_note": None}, "p_action": "update",
        }
        return httpx.Response(200, json=feedback(owner, status="resolved"))

    env.rest_handler.append(handle)
    response = client.patch("/api/admin/feedback/1", headers=headers, json={"status": "resolved", "admin_note": None})
    assert response.status_code == 200 and response.json()["status"] == "resolved"
    ordinary, _ = env.headers()
    assert client.patch("/api/admin/feedback/1", headers=ordinary, json={"status": "resolved"}).status_code == 403


@pytest.mark.parametrize("code,expected", [("P0002", 404), ("42501", 403), ("22023", 409), ("PGRST202", 503)])
def test_admin_rpc_error_mapping(client, api_environment, code, expected):
    env = api_environment
    headers, _ = env.headers(role="admin")
    env.rest_handler.append(lambda request: httpx.Response(400, json={
        "code": code, "message": "private-database-error", "details": None, "hint": None,
    }))
    response = client.patch("/api/admin/users/" + str(uuid4()), headers=headers, json={"status": "inactive"})
    assert response.status_code == expected
    assert "private-database-error" not in response.text


def test_admin_users_page_includes_auth_email(client, api_environment):
    env = api_environment
    headers, owner = env.headers(role="admin")

    def handle(request):
        assert request.url.path == "/rest/v1/rpc/web_admin_users_page"
        assert json.loads(request.content) == {"p_actor_id": owner, "p_limit": 20, "p_offset": 0}
        return httpx.Response(200, json={"items": [{**env.profiles[owner], "email": "admin@example.com",
            "last_sign_in_at": None}], "total": 1, "limit": 20, "offset": 0})

    env.rest_handler.append(handle)
    response = client.get("/api/admin/users", headers=headers)
    assert response.status_code == 200 and response.json()["items"][0]["email"] == "admin@example.com"


@pytest.mark.parametrize("path", ["/api/notifications", "/api/notifications/stream"])
def test_missing_notification_table_is_explicit_and_stream_does_not_start(client, api_environment, path):
    env = api_environment
    headers, _ = env.headers()
    env.rest_handler.append(lambda request: httpx.Response(404, json={
        "code": "PGRST205", "message": "private-database-error", "details": None, "hint": None,
    }))
    response = client.get(path, headers=headers)
    assert response.status_code == 503 and "notifications" in response.json()["detail"]
    assert "private-database-error" not in response.text


def test_notifications_retain_owner_scope(client, api_environment):
    env = api_environment
    headers, owner = env.headers()

    def handle(request):
        assert request.url.params["owner_id"] == "eq." + owner
        assert request.url.params["kind"] == "eq.motion"
        return httpx.Response(200, json=[], headers={"Content-Range": "*/0"})

    env.rest_handler.append(handle)
    assert client.get("/api/notifications", headers=headers).json()["total"] == 0


def test_cors_delete_and_legacy_event_feedback_removal(client):
    response = client.options("/api/feedback/1", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "DELETE",
        "Access-Control-Request-Headers": "Authorization",
    })
    assert response.status_code == 200
    assert client.post("/api/events/" + str(uuid4()) + "/feedback", json={}).status_code == 404
    assert "/api/notifications/stream" in client.app.openapi()["paths"]
