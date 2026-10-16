-- 비전 설치 결과 확인용 SQL. 테이블·권한·데이터를 변경하지 않습니다.
-- schema.sql 실행 후 같은 Supabase 프로젝트의 SQL Editor에서 실행하세요.
-- 첫 결과: 7행 모두 table_exists / rls_enabled / user_read_only /
--          server_can_write=true, read_policy_count>=1이면 기본 설정이 준비된 상태입니다.
-- RLS의 실제 소유권 분리는 별도 사용자 계정으로도 확인해야 합니다.
WITH expected(table_name) AS (
    VALUES
        ('motion_runs'),
        ('motion_events'),
        ('motion_parts'),
        ('motion_photos'),
        ('motion_analyses'),
        ('motion_event_analyses'),
        ('motion_analysis_questions')
), relations AS (
    SELECT table_name, to_regclass(format('public.%I', table_name)) AS relation
    FROM expected
)
SELECT
    r.table_name,
    r.relation IS NOT NULL AS table_exists,
    c.relrowsecurity AS rls_enabled,
    has_table_privilege('authenticated', r.relation, 'SELECT')
        AND NOT has_table_privilege('authenticated', r.relation, 'INSERT')
        AND NOT has_table_privilege('authenticated', r.relation, 'UPDATE')
        AND NOT has_table_privilege('authenticated', r.relation, 'DELETE')
        AS user_read_only,
    has_table_privilege('service_role', r.relation, 'SELECT')
        AND has_table_privilege('service_role', r.relation, 'INSERT')
        AND has_table_privilege('service_role', r.relation, 'UPDATE')
        AND has_table_privilege('service_role', r.relation, 'DELETE')
        AS server_can_write,
    (SELECT count(*) FROM pg_policies p
        WHERE p.schemaname='public' AND p.tablename=r.table_name AND p.cmd='SELECT')
        AS read_policy_count
FROM relations r
LEFT JOIN pg_class c ON c.oid=r.relation
ORDER BY r.table_name;

-- 두 번째 결과: private_bucket / jpeg_only / file_limit_12_mib가 모두 true여야 합니다.
SELECT
    id,
    NOT public AS private_bucket,
    allowed_mime_types=ARRAY['image/jpeg']::TEXT[] AS jpeg_only,
    file_size_limit=12582912 AS file_limit_12_mib
FROM storage.buckets
WHERE id='motion-evidence';

-- 세 번째 결과: authenticated 역할의 SELECT 정책 1행을 확인합니다.
SELECT policyname, cmd, roles
FROM pg_policies
WHERE schemaname='storage' AND tablename='objects'
    AND policyname='motion_evidence_read';

-- 네 번째 결과: RPC 8개 모두 exists / server_can_execute / users_cannot_execute=true.
WITH expected(signature) AS (VALUES
    ('public.motion_start_run(text,timestamp with time zone)'),
    ('public.motion_finish_run(text,text,text)'),
    ('public.motion_recover()'),
    ('public.motion_register_bundle(uuid,jsonb,jsonb)'),
    ('public.motion_queue_auto_analysis(uuid,text,text)'),
    ('public.motion_create_analysis(uuid,uuid,text,text)'),
    ('public.motion_claim_analysis()'),
    ('public.motion_claim_event_analysis()')
), functions AS (
    SELECT signature,to_regprocedure(signature) AS function_id FROM expected
)
SELECT signature,function_id IS NOT NULL AS exists,
    has_function_privilege('service_role',function_id,'EXECUTE') AS server_can_execute,
    NOT has_function_privilege('anon',function_id,'EXECUTE')
        AND NOT has_function_privilege('authenticated',function_id,'EXECUTE') AS users_cannot_execute
FROM functions;
