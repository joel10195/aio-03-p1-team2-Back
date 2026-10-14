"""비밀번호, JWT, Supabase 사용자 인증."""

import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from typing import Annotated
import httpx
import jwt
from fastapi import Depends, HTTPException, Request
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
    user = request.app.state.repo.login_repo.user_by_id(payload["sub"])
    if not user:
        raise HTTPException(401, "등록되지 않은 사용자입니다.")
    return Principal(user["id"], user["role"], payload["exp"])


User = Annotated[Principal, Depends(get_user)]
