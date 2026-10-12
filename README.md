# NoteCam FastAPI 백엔드

민철 담당 서버 코드입니다. React 화면과 OpenCV/Gemini 모듈은 팀원들의 코드에서 이 API에 연결합니다.
DB가 아직 없으므로 임시 SQLite DB와 로컬 이미지 저장소를 사용합니다. 서버를 재시작해도 이벤트, 알림, 피드백은 유지됩니다. 카메라 프레임은 메모리에 최신 1장만 보관합니다.

## 1. 실행하기 (Windows / VS Code PowerShell)

압축을 풀고 `notecam_backend` 폴더를 VS Code에서 엽니다. 터미널 현재 위치에 `pyproject.toml`이 있어야 합니다. 별도 `uv init`은 필요하지 않습니다.

```powershell
uv sync
Copy-Item .env.example .env
uv run uvicorn backend.main:app --reload --no-access-log
```

이미 `.env`를 만들었다면 복사 명령은 생략합니다. 브라우저에서 아래 주소를 엽니다.

- Swagger Docs: http://127.0.0.1:8000/docs
- 서버 상태: http://127.0.0.1:8000/health

기본 실행은 내 PC에서만 접속 가능합니다. 카메라 프로그램을 다른 PC에서 실행할 때는 테스트용 LAN에서 `--host 0.0.0.0`을 추가하고 카메라 송신 주소를 서버 PC의 LAN IP로 설정합니다. 외부 인터넷용 HTTPS 배포 및 도메인 연결은 별도입니다.

## 2. Docs에서 순서대로 확인하기

1. `POST /api/auth/register`에서 일반 사용자 계정을 생성합니다.

```json
{"username":"mincheol","password":"test-password-1234"}
```

2. `POST /api/auth/login`에 같은 정보를 넣고 `access_token`을 복사합니다.
3. Docs 상단 `Authorize` 버튼에서 토큰만 입력합니다. 앞에 `Bearer `를 붙이지 않아도 됩니다.
4. `POST /api/cameras`에 `{"name":"거실 카메라"}`를 넣습니다.
5. 응답의 `id`와 `camera_key`를 보관합니다. 키는 생성 응답에서만 반환됩니다.
6. `PATCH /api/cameras/{camera_id}/away-mode`에 `{"away_mode":true}`를 넣습니다.
7. `POST /api/events/motion`을 호출합니다. 이 API의 `X-Camera-Key`에는 위 카메라 키를 넣습니다. 아래 `camera_id`와 UUID들을 실제 값으로 교체하세요.

```json
{
  "camera_id":"카메라 생성 응답의 UUID",
  "client_event_id":"550e8400-e29b-41d4-a716-446655440000",
  "detected_at":"2026-10-12T19:00:00+09:00"
}
```

8. 응답의 이벤트 `id`를 이용해 `POST /api/events/{event_id}/analysis`를 호출합니다.

```json
{
  "attempt_id":"550e8400-e29b-41d4-a716-446655440001",
  "status":"completed",
  "latency_ms":2400,
  "has_person":true,
  "activity":"사람이 서랍을 열고 있음",
  "risk_level":"caution",
  "summary":"사람이 서랍을 열고 물건을 집는 모습이 관찰되었습니다.",
  "object_changes":[
    {"object":"지갑","change":"기존 위치에서 확인되지 않음","verified":false}
  ]
}
```

9. `GET /api/events`, `GET /api/notifications`에서 저장 결과를 확인합니다. `POST /api/events/{event_id}/images`에서 JPEG/PNG 파일들을 `files`로 보내고 `captured_at`도 입력하면 이벤트에 이미지가 연결됩니다.

`client_event_id`는 감지 사건마다 새 UUID, `attempt_id`는 Gemini 호출 시도마다 새 UUID입니다. 네트워크 오류 때문에 같은 요청을 재전송할 때는 기존 UUID를 그대로 사용합니다. 성공한 분석을 다시 변경하는 것은 409로 차단됩니다.

## 3. 카메라/Gemini 없이 한 번에 테스트하기

서버를 켜 둔 상태에서 새 터미널을 엽니다.

```powershell
uv run python -m scripts.simulate_camera --register --username demo_user --stream-seconds 120
```

비밀번호를 입력하면 일반 사용자, 가상 카메라, 움직임 이벤트, 이미지 6장, AI 실패 1회와 성공 1회를 생성하고 120초 동안 가상 프레임을 보냅니다. 기존 계정을 사용하려면 `--register`를 빼세요. 실행마다 새 가상 카메라와 이벤트를 생성합니다. 출력되는 카메라 ID로 React 영상 연결을 확인할 수 있습니다. 이 도구는 실제 감지나 실제 Gemini 호출을 수행하지 않습니다.

## 4. 관리자 계정 만들기

```powershell
uv run python -m scripts.create_admin
```

이름과 비밀번호를 입력합니다. 관리자 계정으로 `/api/auth/login`하고 Docs의 토큰을 교체하면 `/api/admin/*`을 호출할 수 있습니다. 회원가입 API로 관리자가 되는 것은 금지됩니다. 관리자도 다른 사용자의 이벤트 상세와 이미지를 볼 수 없습니다.

## 5. 담당 기능

| 기능 | 구현 |
| --- | --- |
| FastAPI / CORS / 요청 검증 | 완료 |
| 로컬 회원가입·로그인 / 사용자·관리자 권한 | 완료 |
| Supabase Auth 토큰 검증 | 선택 설정 제공, 실계정 연결 테스트 필요 |
| 카메라 등록·키 인증 / 연결 상태 / 외출 모드 | 완료 |
| 움직임 즉시 접수 / 분석 완료·실패 접수 | 완료 |
| 이미지 업로드·권한 검사 / 이벤트 목록·상세 | 완료 |
| SSE 웹 알림 / 이전 알림 조회 / 읽음 처리 | 완료 |
| Good/Bad 피드백 | 완료 |
| 관리자 호출량·성공률·실패율·평균/p95 지연 / 오류 로그 | 완료 |
| HTTP 프레임 수신 / MJPEG 영상 중계 | 완료, 단일 worker 개발 구성 |
| 팀원 Supabase DB / Storage 연결 | 실제 스키마 확정 후 교체 |
| 스마트폰 푸시 알림 | 확장 작업, 현재 발송하지 않음 |

웹에는 모든 움직임과 분석 결과를 알림으로 전달합니다. `alert_eligible`은 감지 당시 외출 모드이며 사람을 확인한 성공 분석에만 true입니다. 이는 향후 스마트폰 알림 대상 표시이며 실제 발송 결과가 아닙니다. 물건이 사라졌다는 분석은 원철의 기준 이미지 비교/Gemini에서 판단해야 하며 이 서버는 전달받은 결과를 저장합니다.

## 6. 폴더와 읽는 순서

- `backend/main.py`: 서버 생성, CORS, 라우터 등록
- `backend/schemas.py`: 요청·응답 구조와 검증
- `backend/auth.py`: 사용자 토큰·관리자·카메라 인증
- `backend/routers/`: HTTP API 및 소유권 검사
- `backend/repositories/repository.py`: 임시 DB 저장·조회·통계, 교체 지점
- `backend/database.py`: SQLite 테이블 정의와 트랜잭션
- `backend/services/`: 이미지 변환, 프레임 보관과 영상 출력
- `scripts/`: 관리자 생성, 카메라 모의 테스트, 실제 영상 송신 참고 코드
- `docs/API_CONTRACT.md`: 원철·진혁·희래에게 공유할 계약
- `docs/DB_HANDOFF.md`: 임시 테이블과 Supabase 교체 시 협의 사항
- `docs/react_client.js`: React에서 REST·SSE·영상에 연결하는 함수
- `tests/`: 권한, 재전송, 이미지, 통계, 실시간 전송 테스트

## 7. 실제 카메라/동영상으로 영상 중계 확인

원철 모듈과 별개로 송신 예시를 제공했습니다. 카메라를 여는 프로그램은 하나만 실행하세요. 원철 모듈에 통합할 때는 이미 얻은 프레임을 송신하며 웹캠을 다시 열지 않습니다.

```powershell
uv sync --extra camera
$env:CAMERA_KEY = "카메라 생성 응답의 키"
uv run --extra camera python -m scripts.send_video --camera-id "카메라 UUID" --source 0
```

동영상 파일은 `--source "C:\videos\test.mp4"`로 지정합니다. 이 송신 예시는 프레임만 보냅니다. 움직임 감지와 Gemini 이벤트 전송은 원철 코드에서 별도로 연결합니다.

## 8. 테스트

```powershell
uv sync --group dev
uv run pytest -q
```

실시간 SSE/MJPEG 테스트는 임시 로컬 서버와 TCP 포트를 사용합니다. 데이터는 테스트 임시 디렉터리에 생성됩니다.

## 9. 현재 구성의 범위

이 결과물은 실행 가능한 로컬 개발·팀 통합용 백엔드입니다. SQLite 테이블이 팀원들의 최종 DB 스키마를 확정하는 것은 아닙니다. 실제 Supabase DB를 켜는 설정은 아직 없으며 Auth 설정과 DB 교체는 서로 별개입니다.

영상은 HTTP JPEG 업로드와 MJPEG 중계여서 WebRTC보다 지연·트래픽이 큽니다. 기본 5fps 송신 예시를 제공합니다. SSE는 0.5초마다 알림 DB를 조회하며, 연결이 끊기면 마지막 ID로 재접속해 누락된 알림을 이어받습니다. 영상 프레임 공유가 프로세스 메모리에 있으므로 Uvicorn worker는 1개로 실행하세요. Redis 분산 중계, 실제 Supabase 저장·Storage, 운영 배포, 스마트폰 푸시는 후속 작업입니다. 전체 HTTP 요청 로그 수집·프롬프트 편집 UI는 포함하지 않으며 관리자 로그는 접수된 Gemini 실패 시도에 대한 것입니다.

`data/`에 DB, 개인 이미지, 서명 키가 저장됩니다. `.gitignore`로 제외되어 있습니다. 외부 운영 배포 전에는 HTTPS, 공유 rate limit, 이미지 보관 기간, 카메라 키 교체·폐기 기능과 모니터링을 추가하세요. 영상용 단기 ticket이 URL에 포함되므로 실행 예시의 `--no-access-log`를 유지하고 역방향 프록시에서도 해당 쿼리를 기록하지 않도록 설정합니다.
