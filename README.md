# NoteCam 웹 백엔드

현재 담당 범위는 로그인, 움직임 알림 조회/SSE, 이벤트 피드백, 관리자 피드백 조회입니다.
카메라 관리, 프레임 수신, 영상 중계, 움직임/분석 접수, 이미지 처리, 분석 결과 조회 및 관리자 분석 통계·로그는 제거했습니다. 카메라와 Gemini 기능은 다른 담당자가 구현합니다.

## 실행

```powershell
uv sync
Copy-Item .env.example .env
uv run uvicorn backend.main:app --reload --no-access-log
```

이미 `.env`가 있으면 복사 명령은 생략합니다.

- Swagger: http://127.0.0.1:8000/docs
- 서버 상태: http://127.0.0.1:8000/health

## 제공 API

| 기능 | API |
| --- | --- |
| 회원가입 | POST /api/auth/register |
| 로그인 | POST /api/auth/login |
| 현재 사용자 | GET /api/auth/me |
| 움직임 알림 목록 | GET /api/notifications |
| 알림 읽음 처리 | PATCH /api/notifications/{notification_id}/read |
| 움직임 알림 SSE | GET /api/notifications/stream |
| 이벤트 피드백 등록·수정 | POST /api/events/{event_id}/feedback |
| 관리자 피드백 목록 | GET /api/admin/feedback |
| 서버 상태 | GET /health |

분석 완료·실패 알림은 목록, SSE 및 읽음 처리 대상에서 제외합니다.
이벤트 생성과 알림 생성 API는 포함하지 않습니다. 피드백은 DB에 이미 저장된 이벤트의 소유자만 작성할 수 있습니다.
다른 담당자의 이벤트·알림 저장 방식과 공통 DB 연결은 팀에서 협의해야 합니다. 별도 서비스에서 생성한 데이터가 이 서버의 임시 SQLite에 자동으로 연결되지는 않습니다.

## 기능별 코드

- `backend/login/`: 회원가입, 로그인, 인증, 사용자 저장소
- `backend/notifications/`: 움직임 알림 조회, 읽음 처리, SSE
- `backend/feedback/`: 이벤트 피드백
- `backend/admin/`: 관리자 권한, 피드백 목록
- `backend/events/`: 피드백 대상 이벤트 ID·소유자 조회
- `backend/common/`: 공유 저장소 연결, DB 행·시간 변환, 요청 모델
- `backend/main.py`: 앱 생성, CORS, 기능별 라우터 등록
- `backend/database.py`: 임시 SQLite 연결과 기존 테이블 정의
- `backend/config.py`: 환경 설정

기존 DB 데이터와 테이블 구조는 보존합니다. 남아 있는 카메라·분석 테이블 정의는 기존 이벤트·알림·피드백 데이터와의 호환을 위한 것이며 해당 API를 제공하지 않습니다.
`backend/auth.py`, `backend/schemas.py`, `backend/repositories/`는 기존 관리자 생성 스크립트의 import를 연결합니다.

## 관리자 계정

```powershell
uv run python -m scripts.create_admin
```

로컬 로그인 환경에서만 사용합니다. Supabase Auth를 사용할 때는 관리자 역할을 `app_metadata.role`에 설정합니다.

## 테스트

```powershell
uv sync --group dev
uv run pytest -q
```

로그인·권한, 피드백 소유권과 수정, 움직임 알림 필터링, SSE 재접속, DB 데이터 유지, 제거된 API의 404 응답을 검사합니다.
