# 웹 백엔드 API 계약

카메라/OpenCV/Gemini 기능, 영상 중계, 분석 접수·조회·통계 API는 다른 담당자의 구현 범위로 분리했습니다.
현재 API 명세는 `docs/openapi.json`과 실행 서버의 `/docs`에서 확인합니다.

## 인증

- `POST /api/auth/register`: username(영문·숫자·밑줄, 3~40자), password(10~128자). 일반 사용자만 생성합니다.
- `POST /api/auth/login`: username, password를 보내면 access_token, token_type, expires_in을 반환합니다.
- `GET /api/auth/me`: 사용자 id와 role을 반환합니다.
- 보호 API에는 `Authorization: Bearer <access_token>`을 사용합니다.
- Supabase Auth 환경에서 회원가입·로그인은 React Supabase SDK에서 진행합니다.

## 움직임 알림

- `GET /api/notifications?limit=20&offset=0`
- `PATCH /api/notifications/{notification_id}/read`
- `GET /api/notifications/stream?after=0`

알림은 소유자에게만 반환합니다. kind가 motion인 알림만 조회·전송·읽음 처리합니다.
분석 완료·실패 알림과 alert_eligible 필드는 제공하지 않습니다.
SSE 재접속에서는 after 또는 Last-Event-ID를 마지막으로 받은 알림 ID로 설정합니다.
SSE는 Bearer 인증이 필요하므로 React 예제에서는 fetch 스트림을 사용합니다.

## 피드백

`POST /api/events/{event_id}/feedback`

```json
{"rating":"good","comment":"확인했습니다."}
```

rating은 good 또는 bad, comment는 최대 1000자입니다.
기존 이벤트 소유자만 작성할 수 있고, 같은 사용자의 같은 이벤트 피드백을 다시 보내면 수정합니다.
다른 사용자의 이벤트와 없는 이벤트는 404입니다.

## 관리자

`GET /api/admin/feedback?limit=20&offset=0`

관리자에게만 전체 피드백 목록을 반환합니다. 일반 사용자는 403입니다.
목록의 limit는 1~100, offset는 0 이상입니다.

## 데이터 연결

현재 저장소는 임시 SQLite입니다. 이벤트·알림 생성, 카메라 키 인증 및 이미지 업로드 API는 없습니다.
다른 담당자가 저장한 이벤트·알림을 이용하려면 공통 데이터 저장소와 저장 계약을 먼저 연결해야 합니다.
기존 데이터는 삭제하지 않습니다. 기존 카메라·분석 테이블 정의는 데이터 호환을 위해 보존합니다.
