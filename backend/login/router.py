"""회원가입, 로그인, 사용자 인증 라우터."""

from fastapi import APIRouter, HTTPException, Request
from backend.login.services.auth_service import local_only, rate_limit
from backend.login.services.security import User, password_hash, password_matches, issue_token
from backend.login.schemas import Register, Login, TokenResponse

router = APIRouter(prefix="/api/auth", tags=["인증"])


@router.post("/register", status_code=201)
def register(payload: Register, request: Request):
    local_only(request)
    rate_limit(request)
    user = request.app.state.repo.login_repo.create_user(
        payload.username, password_hash(payload.password)
    )
    return {"id": user["id"], "username": user["username"], "role": user["role"]}


@router.post("/login", response_model=TokenResponse)
def login(payload: Login, request: Request):
    local_only(request)
    rate_limit(request)
    user = request.app.state.repo.login_repo.user_by_name(payload.username)
    # 없는 사용자도 해시 검사를 수행해 응답 시간 차이를 줄입니다.
    valid = password_matches(
        payload.password,
        user["password_hash"] if user else request.app.state.dummy_hash,
    )
    if not user or not valid:
        raise HTTPException(401, "사용자 이름 또는 비밀번호를 확인하세요.")
    return {"access_token": issue_token(request, user["id"]), "expires_in": 3600}


@router.get("/me")
def me(user: User):
    return {"id": user.id, "role": user.role}
