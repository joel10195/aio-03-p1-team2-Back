"""로컬 JWT 로그인 또는 Supabase Auth 토큰 확인, 카메라 키 검증."""

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from typing import Annotated
import httpx
import jwt
from fastapi import Depends, Header, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

bearer = HTTPBearer(auto_error=False)


@dataclass
class Principal:
    id: str
    role: str
    expires_at: float


def password_hash(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1
    ).hex()
    return f"{salt}:{digest}"


def password_matches(password: str, encoded: str) -> bool:
    try:
        salt, expected = encoded.split(":")
        actual = hashlib.scrypt(
            password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1
        ).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def issue_token(request: Request, user_id: str, scope="access", seconds=3600, **claims):
    stamp = int(time.time())
    return jwt.encode(
        {
            "sub": user_id,
            "scope": scope,
            "iat": stamp,
            "exp": stamp + seconds,
            "iss": "notecam",
            "aud": "notecam",
            **claims,
        },
        request.app.state.settings.jwt_secret,
        algorithm="HS256",
    )


def decode_token(request: Request, token: str, scope="access"):
    try:
        payload = jwt.decode(
            token,
            request.app.state.settings.jwt_secret,
            algorithms=["HS256"],
            issuer="notecam",
            audience="notecam",
            options={"require": ["sub", "exp", "iat", "scope"]},
        )
        if payload["scope"] != scope:
            raise jwt.InvalidTokenError()
        return payload
    except jwt.InvalidTokenError:
        raise HTTPException(
            401,
            "토큰이 유효하지 않거나 만료되었습니다.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def get_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
):
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            401, "로그인이 필요합니다.", headers={"WWW-Authenticate": "Bearer"}
        )
    settings = request.app.state.settings
    if settings.auth_provider == "supabase":
        # 사용자 편집 가능 user_metadata 대신 app_metadata에 설정된 관리자 역할만 사용합니다.
        try:
            with httpx.Client(timeout=5) as client:
                response = client.get(
                    settings.supabase_url.rstrip("/") + "/auth/v1/user",
                    headers={
                        "apikey": settings.supabase_anon_key,
                        "Authorization": "Bearer " + credentials.credentials,
                    },
                )
            if response.status_code >= 500:
                raise HTTPException(503, "인증 서버에 연결할 수 없습니다.")
            if response.status_code != 200:
                raise HTTPException(401, "로그인 토큰이 유효하지 않습니다.")
            user = response.json()
            # 서명 검증은 위 Auth 서버에서 완료. exp는 스트림 종료 시간 확인용입니다.
            expires = jwt.decode(
                credentials.credentials, options={"verify_signature": False}
            )["exp"]
            if expires <= time.time():
                raise HTTPException(401, "로그인 토큰이 만료되었습니다.")
            return Principal(
                user["id"],
                "admin"
                if user.get("app_metadata", {}).get("role") == "admin"
                else "user",
                expires,
            )
        except httpx.RequestError:
            raise HTTPException(503, "인증 서버에 연결할 수 없습니다.")
        except (KeyError, ValueError, jwt.InvalidTokenError):
            raise HTTPException(401, "로그인 응답을 확인할 수 없습니다.")
    payload = decode_token(request, credentials.credentials)
    user = request.app.state.repo.user_by_id(payload["sub"])
    if not user:
        raise HTTPException(401, "등록되지 않은 사용자입니다.")
    return Principal(user["id"], user["role"], payload["exp"])


User = Annotated[Principal, Depends(get_user)]


def get_admin(user: User):
    if user.role != "admin":
        raise HTTPException(403, "관리자 권한이 필요합니다.")
    return user


Admin = Annotated[Principal, Depends(get_admin)]


def get_camera(request: Request, x_camera_key: Annotated[str | None, Header()] = None):
    if not x_camera_key:
        raise HTTPException(401, "X-Camera-Key가 필요합니다.")
    camera = request.app.state.repo.camera_by_key(
        hashlib.sha256(x_camera_key.encode()).hexdigest()
    )
    if not camera:
        raise HTTPException(401, "유효하지 않은 카메라 키입니다.")
    return camera


Camera = Annotated[dict, Depends(get_camera)]


def owned_camera(request, camera_id, user):
    camera = request.app.state.repo.camera(str(camera_id))
    if not camera or camera["owner_id"] != user.id:
        raise HTTPException(404, "카메라를 찾을 수 없습니다.")
    return camera


def owned_event(request, event_id, user):
    event = request.app.state.repo.event(str(event_id))
    if not event or event["owner_id"] != user.id:
        raise HTTPException(404, "이벤트를 찾을 수 없습니다.")
    return event


def camera_event(request, event_id, camera):
    event = request.app.state.repo.event(str(event_id))
    if not event or event["camera_id"] != camera["id"]:
        raise HTTPException(404, "해당 카메라의 이벤트를 찾을 수 없습니다.")
    return event
