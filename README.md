# NoteCam 웹 백엔드

공용 서버는 Supabase Auth와 SDK 연결을 사용합니다. 서버 기동 때 SQLite 파일이나 테이블을 생성하지 않습니다.
비전 API는 같은 공용 비동기 HTTP 연결 풀과 사용자 컨텍스트를 사용하며, 비전 설정은 별도로 관리합니다.

## 실행

```powershell
uv sync
Copy-Item .env.example .env
uv run uvicorn backend.main:app --reload --no-access-log
```

이미 `.env`가 있으면 복사 명령은 생략합니다.
`SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`와 프런트의
`CORS_ORIGINS`를 설정해야 합니다. 누락된 설정은 시작 시 오류로 알리며 SQLite로 대체하지 않습니다.
테이블 설치 없이 공용 서버만 실행하려면 `VISION_ENABLED=false`로 설정합니다.
비전 실행은 [비전 연결 안내](backend/vision/README.md)를 따릅니다.

- Swagger: http://127.0.0.1:8000/docs
- 서버 상태: http://127.0.0.1:8000/health

개발 환경은 `APP_ENV=dev-local`(로컬 CLI, `.env.dev.local`)과
`APP_ENV=dev`(원격 운영 Supabase, `.env.dev`)로 구분합니다.
설정 방법은 [비전 개발 환경 설정](backend/vision/README.md#개발-환경-선택)을 참고하세요.

## 제공 API

| 기능 | API |
| --- | --- |
| 이메일 회원가입 | POST /api/auth/register |
| 이메일 로그인 | POST /api/auth/login |
| 현재 사용자 | GET /api/auth/me |
| 움직임 알림 목록 | GET /api/notifications |
| 알림 읽음 처리 | PATCH /api/notifications/{notification_id}/read |
| 움직임 알림 SSE | GET /api/notifications/stream |
| 이벤트 피드백 등록·수정 | POST /api/events/{event_id}/feedback |
| 관리자 피드백 목록 | GET /api/admin/feedback |
| 서버 상태 | GET /health |

분석 완료·실패 알림은 목록, SSE 및 읽음 처리 대상에서 제외합니다.
이벤트 생성과 알림 생성 API는 포함하지 않습니다. 피드백은 DB에 이미 저장된 이벤트의 소유자만 작성할 수 있습니다.
알림·피드백·관리자 저장소와 기존 이벤트 조회는 아직 이관 전입니다. 공용 Supabase 연결이 생겼다고 기존 SQLite 쿼리가 자동 변환되지는 않습니다.
해당 저장소와 라우터의 업무 처리는 별도 담당 영역이며, 이번 공용 기반 변경에서는 수정하지 않았습니다.

## 기능별 코드

- `backend/login/`: Supabase Auth 로그인과 현재 사용자 API
- `backend/notifications/`: 움직임 알림 조회, 읽음 처리, SSE
- `backend/feedback/`: 이벤트 피드백
- `backend/admin/`: 관리자 권한, 피드백 목록
- `backend/events/`: 피드백 대상 이벤트 ID·소유자 조회
- `backend/common/supabase.py`: 공용 HTTP 풀, 사용자용·서버 작업용 SDK 생성
- `backend/common/dependencies.py`: Supabase Auth 검증, 요청별 `UserContext`
- `backend/main.py`: 앱 생성, CORS, 기능별 라우터 등록
- `backend/config.py`: 공용 Supabase·CORS 설정과 개발 프로필 선택
- `backend/vision/config.py`: Gemini·모델·촬영·미리보기 설정

기존 DB 파일과 테이블을 삭제하거나 원격 DB 스키마를 변경하지 않습니다.
`main.py`는 `app.state.supabase`에 연결 자원만 보관합니다. 사용자 JWT를 적용한 SDK와 repository는 요청별로 구성합니다.

## 백엔드 회원가입·로그인

`POST /api/auth/login`에 기존 Supabase 사용자의 이메일·비밀번호를 보냅니다.

```json
{"email": "member@example.com", "password": "your-password"}
```

백엔드가 Supabase Auth에 로그인하고 `access_token`, `refresh_token`, `expires_in`, `token_type`을 반환합니다.
`/api/auth/me`와 비전 API에는 `Authorization: Bearer <access_token>`을 보냅니다.
`POST /api/auth/register`에도 같은 이메일·비밀번호를 보내 가입합니다(비밀번호 10~128자).
201 응답의 `user_id`는 Supabase 사용자 ID이고, `email_confirmation_required`가 `true`이면 이메일 인증 후 로그인합니다.
회원가입은 토큰을 반환하지 않으며, 가입 후 `/api/auth/login`을 호출합니다.
갱신·로그아웃 API는 별도 인증 담당자가 구현할 영역입니다.

## 공용 비동기 SDK 사용

`UserContext.client`는 현재 사용자 JWT가 설정된 Supabase `AsyncClient`입니다.
요청 의존성에서 받은 context를 각 기능 repository 생성자에 전달합니다.

```python
from backend.common.dependencies import UserContext

class CameraRepository:
    def __init__(self, context: UserContext):
        self.context = context
        self.client = context.client

    async def list(self):
        response = await (
            self.client.table("cameras")
            .select("id,name")
            .eq("owner_id", self.context.user_id)
            .execute()
        )
        return response.data
```

라우터·서비스도 `async def`를 사용하고 저장소 호출을 `await`합니다.
API는 `build_supabase()`의 `httpx.AsyncClient` 풀을 공유합니다.
감지·업로드·분석 스레드는 `build_worker_supabase()`의 별도 동기 풀을 사용합니다.
모델 로딩·JPEG 변환 등 CPU 작업은 스레드에서 수행합니다.

## 관리자 계정

Supabase Auth의 서버 관리 경로에서 `app_metadata.role`을 설정합니다.
사용자 편집 가능한 `user_metadata`를 관리자 권한으로 사용하지 않습니다. 기존 로컬 관리자 생성 스크립트는 공용 서버에서 사용하지 않습니다.

## 테스트

```powershell
uv sync --group dev
uv run pytest -q tests/test_common_supabase.py
```

공용 서버의 SQLite 미사용, 시작 실패·종료 시 연결 해제, 사용자별 인증 격리,
설정 분리와 미리보기 토큰을 검사합니다. 실제 Supabase나 유료 AI는 호출하지 않습니다.
기존 SQLite 전용 테스트는 각 기능 저장소의 이관과 함께 전환해야 합니다.
