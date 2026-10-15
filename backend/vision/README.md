# 비전 Supabase 연결

비전 데이터는 PostgreSQL의 `motion_*` 테이블 6개(촬영·분석 기록 5개 + 사용자별 질문 1개), JPEG 원본은 private Storage의
`motion-evidence` bucket에 저장합니다. 질문 저장·감지 제어·사진 조회·분석·미리보기 API를 제공합니다.

## 팀 서버에 연결

1. `uv sync`로 의존성을 설치합니다. PostgreSQL 연결에는 `psycopg`를 사용합니다.
2. 팀 공용 `public.cameras(id UUID, owner_id UUID)`와 본인 카메라 조회 RLS를 먼저 준비합니다.
3. `repositories/schema.sql`을 해당 Supabase DB에 한 번 적용합니다.
   테이블·컬럼별 설명, 비전 RLS, private bucket 설정이 들어 있습니다.
4. 서버 환경에 아래 값을 설정하고 기존 `backend.main:app`을 실행합니다.

```dotenv
AUTH_PROVIDER=supabase
SUPABASE_URL=https://프로젝트.supabase.co
SUPABASE_ANON_KEY=사용자_인증용_anon_key
VISION_DATABASE_URL=postgresql://서버_DB_접속_주소
SUPABASE_SERVICE_ROLE_KEY=서버_전용_Storage_key
```

`VISION_DATABASE_URL`이 없으면 공용 서버는 동작하고 비전 요청은 503을 반환합니다.
스키마는 서버 기동 때 자동 변경하지 않습니다. 사용할 YOLO 가중치 파일의 경로는
`MOTION_MODEL_PATH`에 지정합니다. 가중치 파일은 저장소에 포함하지 않습니다.

비전은 **같은 Supabase DB의 `public.cameras`**에 등록된 카메라를 참조합니다.
팀 공용 카메라 API도 해당 테이블을 사용하도록 연결해야 합니다.
인증은 `backend.auth.get_user`의 Supabase 검증을 사용합니다.
로그인·회원가입은 Supabase Auth에서 진행합니다.

## 브라우저 카메라 입력(React·휴대폰)

서버가 웹캠을 여는 방식 대신 브라우저에서 JPEG를 보냅니다. 기존 모션 패키지는 수정하지 않았습니다.

```text
getUserMedia → 원본 해상도 JPEG, 10fps 목표 → 실행별 최신 1장 대기
→ FrameProcessor → 감지 전 3초 / 마지막 움직임 후 3초 사진 묶음
→ 기존 Supabase 저장 → 분석 대기열 → Gemini의 matched·analysis
```

- `POST /api/motion/runs`에 `camera_id`와 감지 설정을 보냅니다. 서버 웹캠 번호인 `camera`는 제거했습니다.
- `POST /api/motion/runs/{run_id}/frames`에 로그인 Bearer 토큰과 multipart를 보냅니다.
  `file`: JPEG, `sequence_no`: 0부터 증가하는 번호, `timestamp_sec`: 촬영 시작 후 상대 초입니다.
  원본 해상도는 유지하며 프레임당 5 MiB·1,600만 픽셀까지 받습니다. 서버 분석은 기존 가로 최대 960을 유지합니다.
- 응답은 HTTP 202와 `{ "sequence_no": 0, "accepted": true, "reason": "accepted" }`입니다.
  입력이 10fps를 초과하면 `accepted: false, reason: "rate_limited"`로 버립니다. 새 프레임을 계속 보내면 됩니다.
- 같은 실행의 번호·촬영 시간은 증가해야 합니다. 409 응답은 순서 오류·해상도 변경·종료된 실행을 뜻합니다.
  첫 촬영 상대 시간은 0부터 시작하고, 이후 서버 시간 흐름과 5초 이상 어긋난 프레임은 거절합니다.
- 한 요청이 끝난 후 다음 프레임을 전송합니다. 서버가 느리면 실제 처리 fps는 낮아지고, 대기 중인 오래된 프레임은 최신 1장으로 교체합니다.
  전체 원본 영상은 저장하지 않으며, 사진 묶음에 선정된 사진만 기존 방식으로 저장합니다.
- 모델 준비 후 입력이 10초간 없으면 실패로 종료합니다. 첫 처리 프레임부터 촬영 시간을 세어 모델 준비 시간이 워밍업 시간을 소진하지 않게 합니다. 입력 중단·중지 시 마지막 묶음은 확보된 사진만 저장하고 이후 문맥은 불완전으로 표시합니다.
- 카메라별 활성 실행 1개, 서버 프로세스당 동시 카메라 2개로 제한합니다. 감지기·추적·3초 버퍼는 실행별로 분리합니다.
  Redis 없이 **Uvicorn worker 1개**를 사용합니다. Gemini는 기존 단일 작업자가 순서대로 분석합니다.
- 사용자·카메라 컬럼은 중복 추가하지 않습니다. `motion_runs.camera_id → cameras.owner_id`로 모든 조회·제어·프레임 입력의 권한을 확인합니다.
- 기존 DB에도 수정된 `repositories/schema.sql`을 다시 적용해야 카메라별 활성 실행 인덱스가 반영됩니다. 자동 적용하지 않습니다.

휴대폰도 가능합니다. 개발 PC의 `http://192.168...` 주소는 카메라 보안 조건을 충족하지 않으므로
휴대폰이 접근할 수 있는 HTTPS 주소가 필요합니다. 로그인에 사용하는 Supabase 주소도 휴대폰에서 접근 가능해야 합니다. 프론트와 API를 같은 HTTPS 출처로 연결하면 공용 CORS 수정이 필요 없습니다.
카메라 권한을 허용해야 하며 탭 종료·새로고침·화면 잠금·절전·백그라운드 제한으로 입력이 끊길 수 있습니다.
브라우저 입력은 창을 닫아도 유지되는 24시간 촬영을 보장하지 않습니다.

## 사용자별 자동 분석 질문

`motion_analysis_questions`는 `user_id`(사용자 PK를 참조하는 PK·FK), `question`,
`updated_at` 세 컬럼으로 사용자마다 질문 하나를 저장합니다.

`GET /api/motion/question`으로 내 질문을 읽고, `PUT /api/motion/question`에
`{"question": "사람이 들어왔나요?"}`를 보내 저장합니다. 사용자 ID는 로그인 정보에서 정합니다.
아직 저장하지 않은 사용자는 서버 기본 질문과 `updated_at: null`을 받습니다.

질문 저장 API는 감지 중에도 사용할 수 있습니다.
모든 사진이 ready가 된 뒤 자동 분석을 등록하는 시점에 현재 질문을 읽어
`motion_analyses.question`에 복사합니다. 기존 대기·완료 이력은 질문 수정의 영향을 받지 않습니다.
현재 질문이 없다면 비전 기본 질문을 사용하며, 수동 재분석은 요청 본문의 질문을 사용합니다.
감지 시작과 질문 저장은 별도 API로 처리합니다.

## Gemini SDK 분석 설정

분석에는 공식 `google-genai` Python SDK를 사용합니다. 프로젝트 루트의 `.env`에
`GEMINI_API_KEY`를 입력하고 서버를 재시작합니다. `.env`는 Git에서 제외됩니다.

```dotenv
GEMINI_API_KEY=
GEMINI_MODEL=gemini-3.8-flash
```

키가 비어 있으면 감지·사진 저장은 동작하고 분석은 queued 상태로 기다립니다.
키를 넣고 재시작하면 기존 대기 묶음부터 처리합니다. 각 분석에 저장된 모델 이름과
질문, 검증한 JPEG를 `generate_content`에 전달하고 JSON 결과를 검증한 뒤 DB에 저장합니다.
SDK의 유료 요청 자동 재시도는 끄며 실패는 기존 분석 이력에 남깁니다.

Gemini 결과는 다음 두 필드만 받습니다. 이전 결과 형식의 변환·조회 호환 처리는 제공하지 않습니다.

```json
{"matched": true, "analysis": "사람이 진열대의 물건을 가방에 넣는 행동이 확인됩니다."}
```

- `matched`: 이번 사진 묶음에서 저장된 질문의 조건을 확인했으면 true입니다.
  조건 미충족 또는 근거 부족은 false이며, `analysis`에 관찰 내용과 이유를 적습니다.
- `analysis`: 한국어 분석 설명(1~2,000자)입니다.
- false 판정도 분석 작업은 `succeeded`입니다. 통신·모델 오류는 `failed`와 `result: null`로 기록합니다.
- 카메라 감지와 분석은 별도 스레드로 실행합니다. 분석은 한 묶음씩 처리합니다.

## 사진 저장과 복구

```text
브라우저 프레임 → 로컬 JPEG + event.json 게시 → DB에 pending 사진 등록
     → private Storage 업로드 → 원본 크기·SHA-256 확인 → ready
     → 묶음 전체 ready 확인 → 자동 분석 queued 등록
```

- 사진에 추가한 필드는 `upload_status`, `byte_size`, `sha256` 세 개입니다.
  소유자는 기존 카메라에서 확인하며 비전 테이블에 owner_id를 반복 저장하지 않습니다.
- 업로드는 감지 스레드와 분리됩니다. 장애 때 촬영을 계속하고 파일을 보존합니다.
- 같은 경로에 다른 내용을 덮어쓰지 않습니다. 응답만 유실되면 기존 원본을 대조합니다.
- 서버 시작 때 완성된 `event.json`을 다시 접수합니다. 실패한 업로드는 기존 작업자가
  30초 간격으로 재확인합니다. 별도 테이블·스케줄러·메시지 브로커는 없습니다.
- pending 사진은 다운로드·분석할 수 없습니다. JPEG 다운로드와 Gemini 입력은
  Storage 원본의 크기·해시를 검사합니다. Gemini에는 JPEG 바이트만 전달합니다.
- 실행 중 서버가 종료되면 실행과 미확정 분석을 실패로 정리합니다.
  사진 복구는 감지 재시작과 별개입니다. 감지와 유료 AI 호출을 자동 재실행하지 않습니다.
- 개발 단계에서는 ready가 된 로컬 원본도 보존합니다. 보관 기간·디스크 정리는 후속 작업입니다.

상시 감지는 브라우저 토큰 만료 후에도 저장해야 하므로 서버 작업자는 DB 접속 정보와
Storage `service_role` 키를 사용합니다. 이 권한은 RLS를 우회합니다.
따라서 FastAPI는 기존 인증 후 **모든 사용자 조회·시작·중지·재분석의 소유권을 검사**합니다.
사용자 JWT로 직접 접근하는 Data API/Storage에도 본인 자료 읽기 RLS를 적용합니다.
이 두 서버 자격증명은 프런트·Git·API 응답·Gemini에 전달하지 않습니다.
수업의 사용자 토큰만 사용하는 업로드 방식과 이 서버 작업자 방식은 이 부분이 다릅니다.
관련 설명은 [Supabase Storage 접근 제어 공식 문서](https://supabase.com/docs/guides/storage/security/access-control)에 있습니다.
