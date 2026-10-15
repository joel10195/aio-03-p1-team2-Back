-- Supabase SQL Editor 또는 로컬 PostgreSQL에서 한 번 적용합니다.
-- 전제: 팀 공용 public.cameras(id UUID, owner_id UUID)가 먼저 존재해야 합니다.
-- 이 파일은 공용 카메라·인증 테이블을 만들거나 변경하지 않습니다.
BEGIN;

CREATE TABLE IF NOT EXISTS public.motion_runs (
    id TEXT PRIMARY KEY, -- 실행 ID(32자리 hex)
    camera_id UUID NOT NULL REFERENCES public.cameras(id), -- 팀 공용 등록 카메라
    config JSONB NOT NULL, -- 브라우저 입력·객체·촬영·미리보기 설정
    status TEXT NOT NULL DEFAULT 'starting' -- 시작 중 / 감지 중 / 중지 중 / 종료 / 실패
        CHECK (status IN ('starting','running','stopping','stopped','failed')),
    requested_at TIMESTAMPTZ NOT NULL, -- 실행 요청 시각
    started_at TIMESTAMPTZ, -- 실제 영상 입력 시작 시각, 촬영 상대 시간의 기준
    finished_at TIMESTAMPTZ, -- 실행 종료 시각
    error_message TEXT -- 실패 사유, 정상 처리에는 NULL
);
CREATE TABLE IF NOT EXISTS public.motion_events (
    id TEXT PRIMARY KEY, -- 사건 ID(실행 ID_e000001 형식)
    run_id TEXT NOT NULL REFERENCES public.motion_runs(id), -- 소속 실행
    detected_at TIMESTAMPTZ NOT NULL, -- 최초 움직임 시각
    capture_state TEXT NOT NULL DEFAULT 'collecting' -- 수집 중 / 완료 / 중단
        CHECK (capture_state IN ('collecting','closed','interrupted'))
);
CREATE TABLE IF NOT EXISTS public.motion_parts (
    id UUID PRIMARY KEY, -- 사건 ID와 순번으로 만든 고정 묶음 ID
    event_id TEXT NOT NULL REFERENCES public.motion_events(id), -- 소속 사건
    part_index INTEGER NOT NULL CHECK (part_index > 0), -- 사건 내 묶음 순번
    metadata JSONB NOT NULL, -- 시작·끝 상대 초, 문맥·증거 충분 여부
    UNIQUE(event_id,part_index)
);
CREATE TABLE IF NOT EXISTS public.motion_photos (
    id UUID PRIMARY KEY, -- 묶음과 사진 순번으로 만든 고정 ID
    part_id UUID NOT NULL REFERENCES public.motion_parts(id), -- 소속 묶음
    sequence_no INTEGER NOT NULL CHECK (sequence_no > 0), -- 묶음 내 촬영 순번
    storage_key TEXT NOT NULL UNIQUE, -- private bucket 내 사용자/실행/묶음/사진.jpg
    timestamp_sec DOUBLE PRECISION NOT NULL CHECK (timestamp_sec >= 0), -- 영상 시작 후 초
    upload_status TEXT NOT NULL DEFAULT 'pending' -- 저장 확인 전 / 원본 확인 완료
        CHECK (upload_status IN ('pending','ready')),
    byte_size INTEGER NOT NULL CHECK (byte_size > 0 AND byte_size <= 12582912), -- 원본 크기
    sha256 TEXT NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'), -- 원본 내용 확인용 해시
    UNIQUE(part_id,sequence_no)
);
CREATE TABLE IF NOT EXISTS public.motion_analyses (
    id UUID PRIMARY KEY, -- 분석 요청 ID
    part_id UUID NOT NULL REFERENCES public.motion_parts(id), -- 분석할 사진 묶음
    origin TEXT NOT NULL DEFAULT 'auto' CHECK (origin IN ('auto','manual')), -- 자동 / 수동
    question TEXT NOT NULL, -- 이번 분석 질문
    model_name TEXT NOT NULL, -- 이번 요청의 모델
    status TEXT NOT NULL DEFAULT 'queued' -- 대기 / 처리 중 / 성공 / 실패
        CHECK (status IN ('queued','running','succeeded','failed')),
    result JSONB, -- 검증된 matched(boolean)·analysis(string), 완료 전 또는 분석 실패 시 NULL
    error_message TEXT, -- 실패 사유
    created_at TIMESTAMPTZ NOT NULL, -- 요청 시각
    finished_at TIMESTAMPTZ, -- 결과 확정 시각
    latency_ms INTEGER CHECK (latency_ms >= 0) -- 분석 처리 시간(ms)
);
CREATE INDEX IF NOT EXISTS motion_runs_camera_time ON public.motion_runs(camera_id,requested_at DESC);
-- 사용자당 자동 분석 질문 하나. 실제 사용한 질문은 motion_analyses.question에 남습니다.
CREATE TABLE IF NOT EXISTS public.motion_analysis_questions (
    user_id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE, -- 질문 소유자(PK 겸 사용자 FK)
    question TEXT NOT NULL CHECK (char_length(btrim(question)) BETWEEN 1 AND 4000), -- 앞으로 사용할 질문
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now() -- 마지막 저장 시각, 수정 때도 갱신
);
-- 기존 서버 전체 1개 제한을 카메라별 1개 제한으로 바꿉니다. 데이터는 유지합니다.
DROP INDEX IF EXISTS public.motion_one_active_run;
CREATE UNIQUE INDEX IF NOT EXISTS motion_one_active_run_per_camera ON public.motion_runs(camera_id)
    WHERE status IN ('starting','running','stopping');
CREATE INDEX IF NOT EXISTS motion_events_run_time ON public.motion_events(run_id,detected_at DESC);
CREATE INDEX IF NOT EXISTS motion_analyses_part_time ON public.motion_analyses(part_id,created_at DESC);
CREATE INDEX IF NOT EXISTS motion_analyses_queue ON public.motion_analyses(status,created_at,id);
CREATE UNIQUE INDEX IF NOT EXISTS motion_one_auto_analysis ON public.motion_analyses(part_id) WHERE origin='auto';

-- 브라우저의 Supabase 토큰에는 본인 자료 읽기만 허용합니다.
-- DB 작성·상태 변경은 인증/소유권을 검사한 FastAPI와 서버 작업자가 담당합니다.
ALTER TABLE public.motion_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.motion_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.motion_parts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.motion_photos ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.motion_analyses ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.motion_analysis_questions ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.motion_runs,public.motion_events,public.motion_parts,public.motion_photos,public.motion_analyses FROM anon,authenticated;
GRANT SELECT ON public.motion_runs,public.motion_events,public.motion_parts,public.motion_photos,public.motion_analyses TO authenticated;
GRANT ALL ON public.motion_runs,public.motion_events,public.motion_parts,public.motion_photos,public.motion_analyses TO service_role;
REVOKE ALL ON public.motion_analysis_questions FROM anon,authenticated;
GRANT SELECT ON public.motion_analysis_questions TO authenticated;
GRANT ALL ON public.motion_analysis_questions TO service_role;
DROP POLICY IF EXISTS motion_question_read ON public.motion_analysis_questions;
CREATE POLICY motion_question_read ON public.motion_analysis_questions FOR SELECT TO authenticated
    USING (user_id=(SELECT auth.uid()));
DROP POLICY IF EXISTS motion_runs_read ON public.motion_runs;
CREATE POLICY motion_runs_read ON public.motion_runs FOR SELECT TO authenticated
    USING (EXISTS (SELECT 1 FROM public.cameras c WHERE c.id=camera_id AND c.owner_id=(SELECT auth.uid())));
DROP POLICY IF EXISTS motion_events_read ON public.motion_events;
CREATE POLICY motion_events_read ON public.motion_events FOR SELECT TO authenticated
    USING (EXISTS (SELECT 1 FROM public.motion_runs r WHERE r.id=run_id));
DROP POLICY IF EXISTS motion_parts_read ON public.motion_parts;
CREATE POLICY motion_parts_read ON public.motion_parts FOR SELECT TO authenticated
    USING (EXISTS (SELECT 1 FROM public.motion_events e WHERE e.id=event_id));
DROP POLICY IF EXISTS motion_photos_read ON public.motion_photos;
CREATE POLICY motion_photos_read ON public.motion_photos FOR SELECT TO authenticated
    USING (EXISTS (SELECT 1 FROM public.motion_parts p WHERE p.id=part_id));
DROP POLICY IF EXISTS motion_analyses_read ON public.motion_analyses;
CREATE POLICY motion_analyses_read ON public.motion_analyses FOR SELECT TO authenticated
    USING (EXISTS (SELECT 1 FROM public.motion_parts p WHERE p.id=part_id));

-- 파일은 JPEG만, 최대 12 MiB. public URL로 공개하지 않습니다.
INSERT INTO storage.buckets(id,name,public,file_size_limit,allowed_mime_types)
    VALUES ('motion-evidence','motion-evidence',false,12582912,ARRAY['image/jpeg'])
    ON CONFLICT (id) DO UPDATE SET public=false,file_size_limit=EXCLUDED.file_size_limit,
        allowed_mime_types=EXCLUDED.allowed_mime_types;
DROP POLICY IF EXISTS motion_evidence_read ON storage.objects;
CREATE POLICY motion_evidence_read ON storage.objects FOR SELECT TO authenticated
    USING (bucket_id='motion-evidence'
        AND (storage.foldername(name))[1]=(SELECT auth.uid())::text
        AND EXISTS (SELECT 1 FROM public.motion_photos p
                    WHERE p.storage_key=name AND p.upload_status='ready'));
NOTIFY pgrst, 'reload schema';
COMMIT;
