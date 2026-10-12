import time
from collections import deque
from fastapi import APIRouter, HTTPException, Request
from backend.auth import User, password_hash, password_matches, issue_token
from backend.schemas import Register, Login, TokenResponse

router = APIRouter(prefix="/api/auth", tags=["인증"])


def local_only(request):
    if request.app.state.settings.auth_provider != "local":
        raise HTTPException(
            400, "Supabase Auth 로그인/회원가입은 React Supabase SDK에서 진행하세요."
        )


def rate_limit(request):
    # 로컬 개발용 간단한 IP별 제한. 공개 서비스 전에는 공유 저장소 기반 제한으로 바꾸세요.
    stamp = time.monotonic()
    key = request.client.host if request.client else "unknown"
    buckets = request.app.state.auth_limits
    for ip in list(buckets):
        if not buckets[ip] or stamp - buckets[ip][-1] > 60:
            del buckets[ip]
    bucket = buckets.setdefault(key, deque())
    while bucket and stamp - bucket[0] > 60:
        bucket.popleft()
    if len(bucket) >= 20:
        raise HTTPException(429, "1분 후 다시 시도하세요.")
    bucket.append(stamp)


@router.post("/register", status_code=201)
def register(payload: Register, request: Request):
    local_only(request)
    rate_limit(request)
    user = request.app.state.repo.create_user(
        payload.username, password_hash(payload.password)
    )
    return {"id": user["id"], "username": user["username"], "role": user["role"]}


@router.post("/login", response_model=TokenResponse)
def login(payload: Login, request: Request):
    local_only(request)
    rate_limit(request)
    user = request.app.state.repo.user_by_name(payload.username)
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
