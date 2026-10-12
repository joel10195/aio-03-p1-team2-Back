# 진혁·희래와 DB 협의

현재 서버는 임시 SQLite를 사용합니다. 최종 Supabase 테이블 생성 책임은 진혁·희래, 민철은 API에서 저장·조회할 repository와 이미지 저장 경로를 연결하는 책임입니다.

## 임시 테이블

| 테이블 | 주요 컬럼 | 관계 / 조건 |
| --- | --- | --- |
| users | id, username, password_hash, role, created_at | 로컬 개발 로그인용. Supabase Auth 전환 시 auth.users 및 역할 정책으로 대체 |
| cameras | id, owner_id, name, key_hash, away_mode, last_seen_at, created_at | 사용자당 여러 카메라. 원문 키를 DB에 저장하지 않음 |
| events | id, owner_id, camera_id, client_event_id, detected_at, created_at, away_mode_at_detection, status, analysis | camera_id → cameras.id. (camera_id, client_event_id) 유일 |
| analysis_attempts | attempt_id, event_id, status, latency_ms, model, prompt_version, error_code, error_message, http_status, created_at, payload | event_id → events.id. 시도 UUID는 전체 유일. 성공·실패 모두 저장 |
| images | id, event_id, content_hash, captured_at, path | event_id → events.id. (event_id, content_hash) 유일. 최대 6장 |
| notifications | id, owner_id, event_id, camera_id, kind, message, created_at, read, alert_eligible | 사용자별 SSE 재접속에 쓰는 증가 ID |
| feedback | id, owner_id, event_id, rating, comment, created_at, updated_at | (owner_id,event_id) 유일, 재등록 시 갱신 |

카메라·이벤트 등 ID는 UUID 문자열입니다. PostgreSQL에서는 UUID 타입을 사용할 수 있습니다. 시간은 UTC로 정규화한 뒤 저장하고 최종 DB에서는 timestamptz를 사용합니다. 구조화된 분석은 jsonb 또는 별도 컬럼으로 협의할 수 있습니다. 개인 이미지 파일은 공개 버킷에 넣지 않습니다.

로컬 users를 제외한 owner_id에는 향후 Supabase Auth의 사용자 UUID가 들어갈 수 있습니다. 임시 DB에서는 Supabase Auth 사용자를 로컬 users에 등록하도록 강제하지 않기 때문에 owner_id의 FK는 아직 없습니다. 최종 DB에서는 auth.users를 참조하도록 팀과 결정합니다.

## Supabase 교체 순서

1. 팀원과 테이블 이름, 컬럼, ID, 소유권 FK, private Storage 버킷을 확정합니다.
2. `repository.py`의 동작을 유지하는 Supabase repository를 구현합니다. 라우터는 저장 방식이 아닌 API 계약을 기준으로 동작합니다.
3. `main.py`에서 repository 생성 지점을 변경합니다. 아직 `DB_PROVIDER=supabase` 같은 동작하지 않는 설정은 제공하지 않습니다.
4. 이벤트 생성과 최초 알림은 같은 트랜잭션이어야 합니다. 분석 시도 저장·이벤트 갱신·분석 알림도 동일 트랜잭션이어야 합니다. Supabase에서는 SQL 함수/RPC로 묶는 방식을 협의합니다. 각각의 REST 호출만 연달아 수행하면 중간 실패 때 데이터가 어긋날 수 있습니다.
5. 증가 알림 ID, 재전송 unique 제약, 실패 후 성공 재시도, 성공 후 변경 금지 동작을 유지합니다.
6. 이미지의 로컬 path를 Storage object key로 변경합니다. `GET /api/images/{id}`의 사용자 소유권 검사와 private 파일 반환 방식도 교체합니다.
7. RLS와 백엔드 권한 검사를 함께 적용하고, service role 키는 React/카메라에 전달하지 않습니다.
8. 자동 테스트를 실제 테스트용 Supabase 프로젝트에 맞춰 실행합니다. 로컬 데이터를 운영 DB로 자동 이동하는 기능은 현재 없습니다.

## Supabase Auth만 먼저 연결할 경우

`.env`에 `AUTH_PROVIDER=supabase`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`를 설정하고 서버를 재시작합니다. React에서 Supabase SDK로 로그인한 access_token을 FastAPI Bearer로 전달합니다. FastAPI는 Supabase `/auth/v1/user`에 확인 요청을 보내 사용자를 검증합니다. 이 설정만으로 데이터 DB가 Supabase로 변경되지는 않습니다.

관리자 역할은 사용자 수정 가능 user_metadata가 아닌, 운영자가 설정한 `app_metadata.role=admin`으로 확인합니다. 실제 프로젝트가 아직 없으므로 이 경로는 실계정 연결 검증 전입니다. 로컬 JWT와 Supabase 토큰을 섞어 사용할 수 없습니다.

## 먼저 공유할 내용

원철: camera_id와 X-Camera-Key, motion/analysis/images/frames API 계약.
희래: Bearer 인증, 이벤트 응답, 이미지의 인증 fetch, SSE 마지막 ID, 영상 ticket 갱신.
진혁: 관리자 접근 권한, 시도 기준 실패율·지연시간 정의, 테이블 및 Storage 계약.
