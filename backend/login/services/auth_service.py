"""Supabase에 로그인하고 발급된 토큰을 반환합니다."""

import httpx
from fastapi import HTTPException
from supabase import AsyncClient
from supabase_auth.errors import AuthApiError, AuthError, AuthWeakPasswordError

from backend.login.schemas import Login, Register, RegisterResponse, TokenResponse


async def login(client: AsyncClient, payload: Login) -> TokenResponse:
    try:
        result = await client.auth.sign_in_with_password({
            "email": str(payload.email), "password": payload.password.get_secret_value(),
        })
    except AuthApiError as exc:
        if exc.status == 429:
            raise HTTPException(429, "잠시 후 다시 시도하세요.") from exc
        if exc.status >= 500:
            raise HTTPException(503, "인증 서버에 연결할 수 없습니다.") from exc
        if exc.code == "email_not_confirmed":
            raise HTTPException(403, "이메일 인증 후 로그인하세요.") from exc
        raise HTTPException(401, "이메일 또는 비밀번호를 확인하세요.") from exc
    except (AuthError, httpx.RequestError) as exc:
        raise HTTPException(503, "인증 서버에 연결할 수 없습니다.") from exc
    if result.session is None:
        raise HTTPException(401, "로그인 결과를 확인할 수 없습니다.")
    return TokenResponse(
        access_token=result.session.access_token,
        refresh_token=result.session.refresh_token,
        expires_in=result.session.expires_in,
        token_type=result.session.token_type,
    )


async def register(client: AsyncClient, payload: Register) -> RegisterResponse:
    try:
        result = await client.auth.sign_up({
            "email": str(payload.email), "password": payload.password.get_secret_value(),
        })
    except AuthApiError as exc:
        if exc.status == 429:
            raise HTTPException(429, "잠시 후 다시 시도하세요.") from exc
        if exc.status >= 500:
            raise HTTPException(503, "인증 서버에 연결할 수 없습니다.") from exc
        if exc.code in {"user_already_exists", "email_exists"}:
            raise HTTPException(409, "이미 가입된 이메일입니다.") from exc
        raise HTTPException(400, "회원가입 정보를 확인하세요.") from exc
    except AuthWeakPasswordError as exc:
        raise HTTPException(400, "비밀번호가 가입 조건을 충족하지 않습니다.") from exc
    except (AuthError, httpx.RequestError) as exc:
        raise HTTPException(503, "인증 서버에 연결할 수 없습니다.") from exc
    if result.user is None:
        raise HTTPException(502, "회원가입 결과를 확인할 수 없습니다.")
    return RegisterResponse(
        user_id=result.user.id, email_confirmation_required=result.session is None,
    )
