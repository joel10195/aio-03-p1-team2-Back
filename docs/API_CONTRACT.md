# 팀 통합 API 계약 v0.1

서버 기본 주소: `http://127.0.0.1:8000`. 전체 요청·응답 스키마는 `/docs`와 `/openapi.json`을 확인합니다.

## 인증

| 호출자 | 인증 |
| --- | --- |
| React 사용자 | Authorization: Bearer 사용자 access_token |
| React 관리자 | 같은 Bearer, 서버가 관리자 역할 추가 검사 |
| 카메라 모듈 | X-Camera-Key: 카메라 생성 응답의 camera_key |
| img MJPEG 요청 | 사용자 Bearer로 발급한 카메라 전용 단기 ticket |

사용자 이름과 비밀번호로 로컬 로그인합니다. 키·토큰은 Git, 브라우저 로그, Gemini 프롬프트에 넣지 않습니다. 관리자 권한으로도 다른 사용자의 실내 이미지나 이벤트 상세를 조회할 수 없습니다.

## API 목록

| Method | 경로 | 호출자 | 기능 |
| --- | --- | --- | --- |
| GET | /health | 모두 | 서버 상태 |
| POST | /api/auth/register | 모두 | 로컬 일반 사용자 가입 |
| POST | /api/auth/login | 모두 | 로컬 로그인 |
| GET | /api/auth/me | 사용자 | 사용자 ID·역할 |
| POST | /api/cameras | 사용자 | 카메라 등록, 키 최초 반환 |
| GET | /api/cameras | 사용자 | 본인 카메라 목록 |
| PATCH | /api/cameras/{id}/away-mode | 사용자 | 외출 모드 변경 |
| POST | /api/cameras/{id}/heartbeat | 카메라 | 연결 상태 갱신 |
| POST | /api/events/motion | 카메라 | 즉시 이벤트 생성·움직임 알림 |
| POST | /api/events/{id}/analysis | 카메라 | 성공/실패 분석 결과 접수·알림 |
| POST | /api/events/{id}/images | 카메라 | multipart 이미지 접수 |
| GET | /api/events | 사용자 | 목록·페이지·필터 |
| GET | /api/events/{id} | 사용자 | 상세 |
| GET | /api/images/{id} | 사용자 | private JPEG 바이트 |
| POST | /api/events/{id}/feedback | 사용자 | good/bad 피드백 등록·수정 |
| GET | /api/notifications | 사용자 | 최근 알림 내림차순 페이지 |
| GET | /api/notifications/stream | 사용자 | SSE 알림 오름차순 이어받기 |
| PATCH | /api/notifications/{id}/read | 사용자 | 읽음 처리 |
| POST | /api/cameras/{id}/frames | 카메라 | 현재 영상 프레임 접수 |
| POST | /api/cameras/{id}/stream-ticket | 사용자 | 단기 영상 접근 URL 발급 |
| GET | /api/cameras/{id}/stream | ticket | MJPEG 응답 |
| GET | /api/admin/stats | 관리자 | 이벤트·분석 통계 |
| GET | /api/admin/latency | 관리자 | 평균/p95/시간별 호출량 |
| GET | /api/admin/logs | 관리자 | Gemini 실패 시도 목록 |
| GET | /api/admin/feedback | 관리자 | 전체 피드백 |
| GET | /api/admin/cameras | 관리자 | 전체 카메라 메타데이터·상태 |

## 원철: 호출 흐름

카메라는 한 프로세스에서 프레임을 읽고, 영상 전송과 감지/분석을 분리합니다. Gemini를 기다리는 동안 영상 프레임을 계속 보낼 수 있도록 큐 또는 별도 스레드를 사용하세요.

1. 평상시에 `POST /api/cameras/{id}/frames`로 JPEG 한 장씩 약 5fps 전송합니다. multipart 필드 이름은 `file`입니다. 저장하지 않으며 이전 프레임을 교체합니다.
2. 감지 즉시 `POST /api/events/motion`으로 camera_id, client_event_id UUID, detected_at ISO8601(시간대 필수)을 전송합니다.
3. 반환된 이벤트 id를 사용해 이미지 1~6장을 `POST /api/events/{id}/images`로 보냅니다. multipart 반복 필드 `files`, 추가 필드 `captured_at` ISO8601. 이미지 순서는 captured_at, id 순입니다. 이번 업로드의 모든 파일에 같은 captured_at이 들어가므로 개별 시간 순서가 필요하면 이미지별 1회 업로드합니다.
4. Gemini 호출 결과를 `POST /api/events/{id}/analysis`로 보냅니다. 성공은 has_person, risk_level, summary 필수. 실패는 error_code, error_message 필수입니다. latency_ms는 Gemini 호출 시작~성공/실패 확인까지 원철 모듈에서 측정합니다. 전체 이벤트 처리시간이 아닙니다.
5. 네트워크 재전송에는 같은 client_event_id/attempt_id를 사용합니다. 새 Gemini 재시도는 새 attempt_id를 사용합니다. 중복 요청은 기존 결과를 반환하고 통계/알림을 늘리지 않습니다. 같은 attempt_id의 내용 변경은 409입니다.
6. 프레임을 보내지 않는 상태에서도 연결을 유지하려면 heartbeat를 10초 간격으로 전송합니다. last_seen_at 기준 30초 이내가 online입니다. 모션 접수도 상태를 갱신합니다.

전송 예시는 `scripts/simulate_camera.py` 및 `scripts/send_video.py`를 확인하세요. 임의의 image URL이나 로컬 파일 경로를 JSON으로 전달하는 방식은 지원하지 않습니다.

실패 분석 예시:

```json
{
  "attempt_id":"550e8400-e29b-41d4-a716-446655440003",
  "status":"failed",
  "latency_ms":1000,
  "model":"gemini",
  "prompt_version":"v1",
  "error_code":"rate_limit",
  "error_message":"Gemini 호출 제한",
  "http_status":429
}
```

상태 전이: pending → failed → failed 또는 completed. pending → completed도 가능합니다. completed 이후 새 분석은 409입니다. 접수한 결과는 카메라에서 실제 보낸 것만 집계하며, 결과 전송 없이 종료된 호출은 자동으로 실패 집계되지 않습니다.

## 희래: React 연결

`docs/react_client.js`에서 REST, SSE, 영상 연결 함수들을 가져갈 수 있습니다. UI는 팀원 구현 범위입니다.

```js
const api = createApi('http://127.0.0.1:8000', async () => accessToken);
const page = await api('/api/events?limit=20&offset=0');
// page: { total, items, limit, offset }
await api(`/api/cameras/${cameraId}/away-mode`, {
  method: 'PATCH', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ away_mode: true }),
});
```

`/api/events`는 camera_id UUID와 status(pending/completed/failed) 필터를 추가할 수 있습니다. 페이지 API의 limit는 1~100, offset는 0 이상입니다.

이미지 응답의 url은 서버 기준 상대 주소이며 Bearer 인증이 필요합니다. `<img src=url>`만으로 표시하지 말고 Authorization 헤더로 fetch → blob → URL.createObjectURL을 사용하고 컴포넌트 정리 시 URL.revokeObjectURL을 호출하세요. 장기 로그인 토큰을 쿼리에 넣지 않습니다.

SSE 이벤트 이름은 `notification`, data는 JSON입니다. 알림 ID는 증가 정수이며 연결 시 `after=마지막ID` 또는 Last-Event-ID 헤더를 사용합니다. 기본 after=0이면 기존 알림부터 전달합니다. UI에서 id로 중복을 제거하고 마지막 ID는 사용자별로 보관하세요. 로그인 토큰이 만료되면 연결이 종료되므로 갱신 후 재접속합니다. 서버 메시지의 모든 문자열은 React 기본 텍스트 렌더링으로 표시하며 HTML로 주입하지 않습니다.

```text
id: 17
event: notification
data: {"id":17,"kind":"analysis","message":"사람이 이동하고 있습니다.", ...}
```

kind는 motion, analysis, analysis_failed입니다. `alert_eligible`은 외출 모드+사람 감지인 분석 완료에만 true이고 웹 알림은 모든 경우 전달합니다. 객체 변화는 이벤트 analysis.object_changes에 있으므로 알림을 클릭하면 이벤트 상세에서 확인합니다.

영상은 stream-ticket을 Bearer로 POST한 뒤 응답 url을 img.src에 넣습니다. ticket은 최대 60초 유효하며 만료 전 새 ticket으로 URL을 교체하세요. 프레임이 없으면 503이고 마지막 프레임이 10초 이상 오래되면 송출하지 않습니다. 시청 중단 시 img src를 제거합니다. `attachLiveImage`에 연결 예시가 있습니다.

## 진혁: 관리자 통계

`GET /api/admin/stats`에 since, until ISO8601 시간을 주면 범위를 제한합니다. since 포함, until 미포함입니다. 이벤트 개수는 detected_at, AI 지표는 호출 결과 접수 created_at 기준입니다. 시간별 호출량 hour는 UTC이며 React에서 한국 시간으로 변환하세요.

- attempt_count: 실제 접수된 Gemini 호출 시도 수. 중복 재전송 제외.
- success_rate / failure_rate: 성공/실패 시도 수 ÷ 전체 시도 수. 0~1 비율.
- average_latency_ms: 성공과 실패를 모두 포함한 평균.
- p95_latency_ms: 전체 latency 정렬 후 ceil(n × 0.95)번째 값.
- person_event_count: 성공한 최종 분석의 has_person=true 이벤트 수.
- 데이터가 없을 때 비율·지연시간은 null. 화면에는 데이터 없음으로 표시.
- camera_count는 기간 필터와 관계없이 전체 등록 카메라 수.

관리자 로그에는 원철이 보낸 error_message가 들어갑니다. 키·요청 원문·개인 이미지 내용을 포함하지 않는 오류 문구로 통일하세요. 프롬프트 버전은 분석 시도에서 기록하지만 프롬프트 편집 API는 현재 없습니다.

## 응답 오류

401 인증 실패, 403 관리자 권한 없음, 404 없는 데이터 또는 타인 소유 데이터, 409 중복 ID 충돌·완료 후 변경·이름 충돌, 413 이미지 5MB 초과, 422 요청 검증 실패, 503 영상 없음 또는 인증 서버 연결 실패. 물건이 실제 사라졌는지는 서버가 판정하지 않습니다. Gemini 모듈은 기준 이미지와 시야/가림 조건을 고려해야 합니다.
