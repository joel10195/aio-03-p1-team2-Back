"""로컬 인증 모드와 로그인 요청 제한."""

import time
from collections import deque
from fastapi import HTTPException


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
