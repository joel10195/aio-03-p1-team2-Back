-- 새 Supabase 프로젝트용 카메라 + 비전 통합 설치 SQL
-- 사용: Supabase SQL Editor에서 파일 전체를 postgres 역할로 실행합니다.
-- 포함: cameras 1개 + motion_* 7개 + RLS/권한 + private Storage + 서버 RPC 8개.
-- 기준: backend/vision/repositories/schema.sql의 현재 버전과 기존 카메라 컬럼.
-- 기존 설계서의 profiles/feedback/admin_audit_logs는 만들거나 변경하지 않습니다.
-- cameras.owner_id는 Supabase Auth의 auth.users.id를 참조합니다.
-- 카메라 등록·수정·삭제는 소유권을 검사한 서버 API가 수행합니다.
-- 이 파일은 테이블·권한을 설치하며 카메라 등록 API나 사용자 계정을 만들지 않습니다.
-- 설치는 하나의 트랜잭션입니다. 중간 오류가 나면 전체가 롤백됩니다.
-- 기존의 다른 버전 스키마를 자동으로 변환하는 마이그레이션은 아닙니다.

BEGIN;

-- 1. 카메라 등록 정보. 사용자 인증과 소유권으로 접근을 제어합니다.
CREATE TABLE IF NOT EXISTS public.cameras (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id UUID NOT NULL REFERENCES auth.users(id),
    name TEXT NOT NULL,
    away_mode BOOLEAN NOT NULL DEFAULT false,
    last_seen_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS cameras_owner_created
    ON public.cameras(owner_id,created_at DESC);
COMMENT ON TABLE public.cameras IS '카메라: 소유자별 등록 카메라';
COMMENT ON COLUMN public.cameras.owner_id IS 'Supabase Auth 사용자 ID';
ALTER TABLE public.cameras ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.cameras FROM PUBLIC,anon,authenticated;
GRANT SELECT ON public.cameras TO authenticated;
GRANT ALL ON public.cameras TO service_role;
DROP POLICY IF EXISTS cameras_owner_read ON public.cameras;
CREATE POLICY cameras_owner_read ON public.cameras
    FOR SELECT TO authenticated USING (owner_id=(SELECT auth.uid()));

-- 2. 비전 테이블·사진 Storage·분석 작업 RPC.

DO $vision_prerequisites$
DECLARE
    camera_table REGCLASS := to_regclass('public.cameras');
BEGIN
    IF camera_table IS NULL THEN
        RAISE EXCEPTION '비전 설치 전 public.cameras 테이블이 필요합니다.'
            USING HINT = '공용 카메라 스키마를 먼저 적용하세요. 이 파일은 cameras를 생성하지 않습니다.';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid=camera_table AND attname='id'
            AND attnum>0 AND NOT attisdropped AND atttypid='uuid'::regtype
    ) THEN
        RAISE EXCEPTION 'public.cameras.id는 UUID 타입이어야 합니다.';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_attribute
        WHERE attrelid=camera_table AND attname='owner_id'
            AND attnum>0 AND NOT attisdropped AND atttypid='uuid'::regtype
    ) THEN
        RAISE EXCEPTION 'public.cameras.owner_id는 UUID 타입이어야 합니다.';
    END IF;
END;
$vision_prerequisites$;

-- 실행 → 사건 → 사진 묶음 → 사진 → 개별 분석 / 사건 종합 분석.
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
-- 마지막 묶음이 먼저 업로드되어도 앞 묶음을 기다릴 수 있도록 전체 묶음 수를 보존합니다.
ALTER TABLE public.motion_events ADD COLUMN IF NOT EXISTS final_part_index INTEGER
    CHECK (final_part_index > 0);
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
CREATE TABLE IF NOT EXISTS public.motion_event_analyses (
    id UUID PRIMARY KEY, -- 서버에서 생성한 종합 분석 ID
    event_id TEXT NOT NULL UNIQUE REFERENCES public.motion_events(id), -- 사건당 종합 분석 1회
    question TEXT NOT NULL, -- 사건에 고정한 분석 질문
    model_name TEXT NOT NULL, -- 사건에 고정한 모델
    sources JSONB NOT NULL, -- 시간순 묶음·자동 분석 결과의 고정 사본
    status TEXT NOT NULL CHECK (status IN ('running','succeeded','failed')),
    result JSONB, -- matched(boolean)·analysis(string), 실패 시 NULL
    error_message TEXT, -- 실패 사유
    created_at TIMESTAMPTZ NOT NULL, -- 종합 분석 접수 시각
    finished_at TIMESTAMPTZ, -- 결과 확정 시각
    latency_ms INTEGER CHECK (latency_ms >= 0) -- 종합 분석 처리 시간(ms)
);
CREATE INDEX IF NOT EXISTS motion_runs_camera_time ON public.motion_runs(camera_id,requested_at DESC);
-- 사용자당 자동 분석 질문 하나. 실제 사용한 질문은 motion_analyses.question에 남습니다.
CREATE TABLE IF NOT EXISTS public.motion_analysis_questions (
    user_id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE, -- 질문 소유자(PK 겸 사용자 FK)
    question TEXT NOT NULL CHECK (char_length(btrim(question)) BETWEEN 1 AND 4000), -- 앞으로 사용할 질문
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now() -- 마지막 저장 시각, 수정 때도 갱신
);
COMMENT ON TABLE public.motion_runs IS '비전: 카메라 감지 실행';
COMMENT ON TABLE public.motion_events IS '비전: 연속된 움직임 사건';
COMMENT ON TABLE public.motion_parts IS '비전: 사건을 나눈 사진 묶음';
COMMENT ON TABLE public.motion_photos IS '비전: private Storage 사진 원본의 등록 정보';
COMMENT ON TABLE public.motion_analyses IS '비전: 묶음별 자동·수동 분석 이력';
COMMENT ON TABLE public.motion_event_analyses IS '비전: 여러 묶음의 자동 분석 결과를 종합한 사건 결과';
COMMENT ON TABLE public.motion_analysis_questions IS '비전: 사용자별 자동 분석 질문';
-- 기존 서버 전체 1개 제한을 카메라별 1개 제한으로 바꿉니다. 데이터는 유지합니다.
DROP INDEX IF EXISTS public.motion_one_active_run;
CREATE UNIQUE INDEX IF NOT EXISTS motion_one_active_run_per_camera ON public.motion_runs(camera_id)
    WHERE status IN ('starting','running','stopping');
CREATE INDEX IF NOT EXISTS motion_events_run_time ON public.motion_events(run_id,detected_at DESC);
CREATE INDEX IF NOT EXISTS motion_analyses_part_time ON public.motion_analyses(part_id,created_at DESC);
CREATE INDEX IF NOT EXISTS motion_analyses_queue ON public.motion_analyses(status,created_at,id);
CREATE UNIQUE INDEX IF NOT EXISTS motion_one_auto_analysis ON public.motion_analyses(part_id) WHERE origin='auto';
CREATE INDEX IF NOT EXISTS motion_events_closed ON public.motion_events(detected_at,id)
    WHERE capture_state='closed' AND final_part_index > 1;

-- 브라우저의 Supabase 토큰에는 본인 자료 읽기만 허용합니다.
-- DB 작성·상태 변경은 인증/소유권을 검사한 FastAPI와 서버 작업자가 담당합니다.
ALTER TABLE public.motion_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.motion_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.motion_parts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.motion_photos ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.motion_analyses ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.motion_event_analyses ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.motion_analysis_questions ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.motion_runs,public.motion_events,public.motion_parts,public.motion_photos,public.motion_analyses FROM anon,authenticated;
GRANT SELECT ON public.motion_runs,public.motion_events,public.motion_parts,public.motion_photos,public.motion_analyses TO authenticated;
GRANT ALL ON public.motion_runs,public.motion_events,public.motion_parts,public.motion_photos,public.motion_analyses TO service_role;
REVOKE ALL ON public.motion_event_analyses FROM anon,authenticated;
GRANT SELECT ON public.motion_event_analyses TO authenticated;
GRANT ALL ON public.motion_event_analyses TO service_role;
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
DROP POLICY IF EXISTS motion_event_analyses_read ON public.motion_event_analyses;
CREATE POLICY motion_event_analyses_read ON public.motion_event_analyses FOR SELECT TO authenticated
    USING (EXISTS (SELECT 1 FROM public.motion_events e
        JOIN public.motion_runs r ON r.id=e.run_id
        JOIN public.cameras c ON c.id=r.camera_id
        WHERE e.id=event_id AND c.owner_id=(SELECT auth.uid())));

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
-- 한 요청에서 함께 확정해야 하는 상태 변경만 RPC로 제공합니다.
-- 모든 함수는 호출자 권한으로 실행하며 서버 역할만 호출할 수 있습니다.
CREATE OR REPLACE FUNCTION public.motion_start_run(p_run_id TEXT, p_started_at TIMESTAMPTZ)
RETURNS VOID LANGUAGE sql SECURITY INVOKER SET search_path='' AS $$
    UPDATE public.motion_runs SET started_at=p_started_at,
        status=CASE WHEN status='stopping' THEN 'stopping' ELSE 'running' END
        WHERE id=p_run_id AND status IN ('starting','running','stopping');
$$;

CREATE OR REPLACE FUNCTION public.motion_finish_run(p_run_id TEXT, p_status TEXT, p_error TEXT)
RETURNS VOID LANGUAGE plpgsql SECURITY INVOKER SET search_path='' AS $$
BEGIN
    IF p_status NOT IN ('stopped','failed') THEN
        RAISE EXCEPTION USING ERRCODE='PT422', MESSAGE='종료 상태가 유효하지 않습니다.';
    END IF;
    UPDATE public.motion_runs SET status=p_status,finished_at=now(),error_message=p_error
        WHERE id=p_run_id AND (status!='failed' OR p_status='failed');
    UPDATE public.motion_events SET capture_state='interrupted'
        WHERE run_id=p_run_id AND capture_state='collecting';
END;
$$;

CREATE OR REPLACE FUNCTION public.motion_recover()
RETURNS VOID LANGUAGE plpgsql SECURITY INVOKER SET search_path='' AS $$
BEGIN
    UPDATE public.motion_runs SET status='failed',finished_at=now(),
        error_message='서버 재시작으로 실행이 중단됐습니다.'
        WHERE status IN ('starting','running','stopping');
    UPDATE public.motion_events SET capture_state='interrupted' WHERE capture_state='collecting';
    UPDATE public.motion_analyses SET status='failed',finished_at=now(),
        error_message='서버 재시작으로 분석 결과를 확인하지 못했습니다.' WHERE status='running';
    UPDATE public.motion_event_analyses SET status='failed',finished_at=now(),
        error_message='서버 재시작으로 사건 분석 결과를 확인하지 못했습니다.' WHERE status='running';
END;
$$;

CREATE OR REPLACE FUNCTION public.motion_register_bundle(p_part_id UUID, p_bundle JSONB, p_photos JSONB)
RETURNS UUID LANGUAGE plpgsql SECURITY INVOKER SET search_path='' AS $$
DECLARE
    v_run public.motion_runs%ROWTYPE;
    v_owner UUID;
    v_event TEXT := p_bundle->>'event_id';
    v_index INTEGER := (p_bundle->>'part_index')::integer;
    v_final BOOLEAN := (p_bundle->>'episode_end')::boolean;
    v_state TEXT;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended(p_part_id::text,0));
    IF EXISTS(SELECT 1 FROM public.motion_parts WHERE id=p_part_id) THEN
        IF v_final THEN
            UPDATE public.motion_events SET capture_state='closed',final_part_index=v_index WHERE id=v_event;
        END IF;
        RETURN p_part_id;
    END IF;
    SELECT r.* INTO v_run FROM public.motion_runs r WHERE r.id=p_bundle->>'run_id' FOR UPDATE;
    IF NOT FOUND OR v_run.started_at IS NULL THEN
        RAISE EXCEPTION USING ERRCODE='PT422', MESSAGE='촬영 시작 정보가 없는 실행입니다.';
    END IF;
    SELECT owner_id INTO STRICT v_owner FROM public.cameras WHERE id=v_run.camera_id;
    IF jsonb_array_length(p_photos) NOT BETWEEN 1 AND 6 THEN
        RAISE EXCEPTION USING ERRCODE='PT422', MESSAGE='사진 묶음은 1~6장이어야 합니다.';
    END IF;
    v_state := CASE WHEN v_final THEN 'closed'
        WHEN v_run.status IN ('stopped','failed') THEN 'interrupted' ELSE 'collecting' END;
    INSERT INTO public.motion_events(id,run_id,detected_at,capture_state)
        VALUES(v_event,v_run.id,
            v_run.started_at + make_interval(secs => (p_bundle->>'trigger_sec')::double precision),v_state)
        ON CONFLICT(id) DO NOTHING;
    IF v_final THEN
        UPDATE public.motion_events SET capture_state='closed',final_part_index=v_index WHERE id=v_event;
    END IF;
    INSERT INTO public.motion_parts(id,event_id,part_index,metadata)
        VALUES(p_part_id,v_event,v_index,jsonb_build_object(
            'start_sec',p_bundle->'start_sec','end_sec',p_bundle->'end_sec',
            'context_complete',p_bundle->'context_complete','evidence_complete',p_bundle->'evidence_complete'));
    INSERT INTO public.motion_photos(id,part_id,sequence_no,storage_key,timestamp_sec,byte_size,sha256)
        SELECT p.id,p_part_id,p.sequence_no,
            v_owner::text||'/'||v_run.id||'/'||p_part_id::text||'/'||p.id::text||'.jpg',
            p.timestamp_sec,p.byte_size,p.sha256
        FROM jsonb_to_recordset(p_photos) AS p(id UUID,sequence_no INTEGER,
            timestamp_sec DOUBLE PRECISION,byte_size INTEGER,sha256 TEXT);
    RETURN p_part_id;
END;
$$;

CREATE OR REPLACE FUNCTION public.motion_queue_auto_analysis(p_part_id UUID,p_model TEXT,p_question TEXT)
RETURNS VOID LANGUAGE plpgsql SECURITY INVOKER SET search_path='' AS $$
DECLARE
    v_event TEXT;
    v_previous public.motion_analyses%ROWTYPE;
    v_question TEXT;
BEGIN
    SELECT e.id INTO v_event FROM public.motion_events e
        JOIN public.motion_parts p ON p.event_id=e.id WHERE p.id=p_part_id FOR UPDATE OF e;
    PERFORM 1 FROM public.motion_parts WHERE id=p_part_id FOR UPDATE;
    IF NOT EXISTS(SELECT 1 FROM public.motion_photos WHERE part_id=p_part_id)
        OR EXISTS(SELECT 1 FROM public.motion_photos WHERE part_id=p_part_id AND upload_status!='ready') THEN
        RAISE EXCEPTION USING ERRCODE='PT409', MESSAGE='사진 저장이 끝나지 않았습니다. pending 사진은 분석할 수 없습니다.';
    END IF;
    IF EXISTS(SELECT 1 FROM public.motion_analyses WHERE part_id=p_part_id AND origin='auto') THEN RETURN; END IF;
    SELECT a.* INTO v_previous FROM public.motion_analyses a
        JOIN public.motion_parts p ON p.id=a.part_id WHERE p.event_id=v_event AND a.origin='auto'
        ORDER BY p.part_index LIMIT 1;
    SELECT q.question INTO v_question FROM public.motion_parts p
        JOIN public.motion_events e ON e.id=p.event_id JOIN public.motion_runs r ON r.id=e.run_id
        JOIN public.cameras c ON c.id=r.camera_id
        LEFT JOIN public.motion_analysis_questions q ON q.user_id=c.owner_id WHERE p.id=p_part_id;
    INSERT INTO public.motion_analyses(id,part_id,origin,question,model_name,created_at)
        VALUES(gen_random_uuid(),p_part_id,'auto',
            COALESCE(v_previous.question,v_question,p_question),COALESCE(v_previous.model_name,p_model),now());
END;
$$;

CREATE OR REPLACE FUNCTION public.motion_create_analysis(p_part_id UUID,p_owner_id UUID,p_question TEXT,p_model TEXT)
RETURNS UUID LANGUAGE plpgsql SECURITY INVOKER SET search_path='' AS $$
DECLARE v_id UUID := gen_random_uuid();
BEGIN
    PERFORM 1 FROM public.motion_parts p JOIN public.motion_events e ON e.id=p.event_id
        JOIN public.motion_runs r ON r.id=e.run_id JOIN public.cameras c ON c.id=r.camera_id
        WHERE p.id=p_part_id AND c.owner_id=p_owner_id FOR UPDATE OF p;
    IF NOT FOUND THEN
        RAISE EXCEPTION USING ERRCODE='PT409', MESSAGE='사진 묶음의 소유자를 확인할 수 없습니다.';
    END IF;
    IF NOT EXISTS(SELECT 1 FROM public.motion_photos WHERE part_id=p_part_id)
        OR EXISTS(SELECT 1 FROM public.motion_photos WHERE part_id=p_part_id AND upload_status!='ready') THEN
        RAISE EXCEPTION USING ERRCODE='PT409', MESSAGE='사진 저장이 끝나지 않았습니다. pending 사진은 분석할 수 없습니다.';
    END IF;
    INSERT INTO public.motion_analyses(id,part_id,origin,question,model_name,created_at)
        VALUES(v_id,p_part_id,'manual',p_question,p_model,now());
    RETURN v_id;
END;
$$;

CREATE OR REPLACE FUNCTION public.motion_claim_analysis()
RETURNS JSONB LANGUAGE plpgsql SECURITY INVOKER SET search_path='' AS $$
DECLARE v_job public.motion_analyses%ROWTYPE;
BEGIN
    SELECT * INTO v_job FROM public.motion_analyses WHERE status='queued'
        ORDER BY created_at,id LIMIT 1 FOR UPDATE SKIP LOCKED;
    IF NOT FOUND THEN RETURN NULL; END IF;
    UPDATE public.motion_analyses SET status='running' WHERE id=v_job.id RETURNING * INTO v_job;
    RETURN to_jsonb(v_job);
END;
$$;

CREATE OR REPLACE FUNCTION public.motion_claim_event_analysis()
RETURNS JSONB LANGUAGE plpgsql SECURITY INVOKER SET search_path='' AS $$
DECLARE v_event TEXT; v_sources JSONB; v_job public.motion_event_analyses%ROWTYPE;
BEGIN
    SELECT e.id INTO v_event FROM public.motion_events e
        WHERE e.capture_state='closed' AND e.final_part_index>1
        AND NOT EXISTS(SELECT 1 FROM public.motion_event_analyses s WHERE s.event_id=e.id)
        AND (SELECT count(*) FROM public.motion_parts p WHERE p.event_id=e.id)=e.final_part_index
        AND (SELECT max(p.part_index) FROM public.motion_parts p WHERE p.event_id=e.id)=e.final_part_index
        AND NOT EXISTS(SELECT 1 FROM public.motion_parts p LEFT JOIN public.motion_analyses a
            ON a.part_id=p.id AND a.origin='auto' WHERE p.event_id=e.id
            AND (a.id IS NULL OR a.status NOT IN ('succeeded','failed')))
        ORDER BY e.detected_at,e.id LIMIT 1 FOR UPDATE OF e SKIP LOCKED;
    IF NOT FOUND THEN RETURN NULL; END IF;
    SELECT jsonb_agg(jsonb_build_object(
        'part_id',p.id,'part_index',p.part_index,'metadata',p.metadata,'analysis_id',a.id,
        'question',a.question,'model_name',a.model_name,'status',a.status,'result',a.result,
        'error_message',a.error_message,'created_at',a.created_at,'finished_at',a.finished_at,
        'latency_ms',a.latency_ms) ORDER BY p.part_index)
        INTO v_sources FROM public.motion_parts p LEFT JOIN public.motion_analyses a
        ON a.part_id=p.id AND a.origin='auto' WHERE p.event_id=v_event;
    INSERT INTO public.motion_event_analyses(id,event_id,question,model_name,sources,status,created_at)
        VALUES(gen_random_uuid(),v_event,v_sources->0->>'question',v_sources->0->>'model_name',v_sources,'running',now())
        ON CONFLICT(event_id) DO NOTHING RETURNING * INTO v_job;
    IF NOT FOUND THEN RETURN NULL; END IF;
    RETURN to_jsonb(v_job);
END;
$$;

-- 함수의 기본 PUBLIC 실행 권한을 제거하고 서버 역할만 허용합니다.
DO $motion_rpc_permissions$
DECLARE v_function REGPROCEDURE;
BEGIN
    FOR v_function IN SELECT p.oid::regprocedure FROM pg_proc p
        JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='public'
        AND p.proname IN ('motion_start_run','motion_finish_run','motion_recover',
            'motion_register_bundle','motion_queue_auto_analysis','motion_create_analysis',
            'motion_claim_analysis','motion_claim_event_analysis')
    LOOP
        EXECUTE format('REVOKE ALL ON FUNCTION %s FROM PUBLIC,anon,authenticated',v_function);
        EXECUTE format('GRANT EXECUTE ON FUNCTION %s TO service_role',v_function);
    END LOOP;
END;
$motion_rpc_permissions$;

NOTIFY pgrst, 'reload schema';
COMMIT;


-- 설치 결과: camera_ready=true, vision_table_count=7, server_rpc_count=8,
-- private_bucket_ready=true인지 확인합니다.
SELECT
    EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
        WHERE n.nspname='public' AND c.relname='cameras' AND c.relrowsecurity)
        AS camera_ready,
    (SELECT count(*) FROM information_schema.tables WHERE table_schema='public'
        AND table_name IN ('motion_runs','motion_events','motion_parts','motion_photos',
            'motion_analyses','motion_event_analyses','motion_analysis_questions'))
        AS vision_table_count,
    (SELECT count(DISTINCT p.proname) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
        WHERE n.nspname='public' AND p.proname IN ('motion_start_run','motion_finish_run',
            'motion_recover','motion_register_bundle','motion_queue_auto_analysis',
            'motion_create_analysis','motion_claim_analysis','motion_claim_event_analysis'))
        AS server_rpc_count,
    EXISTS (SELECT 1 FROM storage.buckets WHERE id='motion-evidence' AND NOT public
        AND file_size_limit=12582912 AND allowed_mime_types=ARRAY['image/jpeg']::TEXT[])
        AS private_bucket_ready;
