"""서버 시작 때 서비스 구현체를 한 번 만들고, 종료 때 역순으로 정리합니다.

main.py가 build_motion_services(settings)를 열어 app.state.motion에 보관합니다.
이 파일은 객체를 연결하는 곳이며, 서비스가 자동 검색되는 컨테이너는 아닙니다.
카메라는 브라우저에서 열고, 서버는 실행별 JPEG 프레임을 받습니다.
"""

from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from functools import partial

import httpx
from filelock import FileLock, Timeout
from supabase import Client

from backend.config import Settings
from backend.vision.models.analyses import DEFAULT_ANALYSIS_QUESTION
from backend.vision.repositories.motion_repository import MotionRepository
from backend.vision.repositories.supabase_client import motion_client
from backend.vision.services.gemini_service import GeminiAnalyzer
from backend.vision.services.motion_analysis_service import MotionAnalysisService
from backend.vision.services.motion_evidence_service import MotionEvidenceService
from backend.vision.services.motion_factory import create_motion
from backend.vision.services.motion_files import LocalFileStore
from backend.vision.services.motion_preview_service import MotionPreviewService
from backend.vision.services.motion_run_service import MotionRunService
from backend.vision.services.motion_runtime import LocalMotionRuntime
from backend.vision.services.motion_storage import SupabasePhotoStore
from backend.vision.services.motion_workers import AnalysisWorker, IngestionWorker


@dataclass
class MotionServices:
    # main.py에 전달할 도메인별 서비스 구현체입니다.
    runs: MotionRunService
    evidence: MotionEvidenceService
    analyses: MotionAnalysisService
    preview: MotionPreviewService
    client: Client
    http: httpx.Client


@contextmanager
def build_motion_services(settings: Settings):
    # 팀 공용 서버는 비전 설정 없이도 실행됩니다. 비전 API 요청에는 의존성 함수가 503을 반환합니다.
    if not (settings.auth_provider == "supabase" and settings.supabase_secret_key):
        yield None
        return
    with ExitStack() as resources:
        root = settings.data_dir / "motion"
        root.mkdir(parents=True, exist_ok=True)
        # 한 프로세스가 실행별 입력 메모리·분석 작업을 소유합니다. 다중 worker를 막습니다.
        try:
            # lifespan의 진입·종료는 서로 다른 스레드에서 실행될 수 있습니다.
            resources.enter_context(
                FileLock(root / ".runtime.lock", timeout=0, thread_local=False)
            )
        except Timeout as exc:
            raise RuntimeError(
                "비전 서버는 같은 DATA_DIR에서 worker 1개로 실행하세요."
            ) from exc

        # HTTP 풀에는 인증 헤더를 저장하지 않습니다. 요청별 SDK가 자기 헤더를 보냅니다.
        # DB 세션 잠금을 사용하지 않으므로 DB당 서버 1개·worker 1개로 운영합니다.
        http = resources.enter_context(httpx.Client(timeout=5))
        client = motion_client(settings, http)
        repository = MotionRepository(client)
        repository.check_schema()
        repository.recover()
        files = LocalFileStore(root / "captures")
        storage = SupabasePhotoStore(
            settings.supabase_url, settings.supabase_secret_key
        )
        resources.callback(storage.close)
        ingestion = IngestionWorker(
            repository,
            files,
            storage,
            settings.gemini_model,
            DEFAULT_ANALYSIS_QUESTION,
        )
        runtime = LocalMotionRuntime(
            partial(create_motion, settings=settings),
            ingestion.notify,
            repository.start_run,
            repository.finish_run,
            max_active_runs=settings.motion_max_active_runs,
        )

        # API 키가 없으면 감지와 사진 조회는 제공하고, 분석은 queued로 보관합니다.
        if settings.gemini_api_key:
            analyzer = GeminiAnalyzer(
                settings.gemini_api_key,
                storage,
                settings.gemini_timeout_sec,
                settings.gemini_max_image_bytes,
            )
            resources.callback(analyzer.close)
            worker = AnalysisWorker(repository, analyzer, settings.gemini_timeout_sec)
            worker.start()
            resources.callback(worker.close)

        ingestion.start()
        resources.callback(ingestion.close)
        resources.callback(runtime.close)

        # FastAPI 의존성 함수가 여기서 만든 동일한 서비스 객체를 요청에 전달합니다.
        yield MotionServices(
            MotionRunService(repository, runtime),
            MotionEvidenceService(repository, storage),
            MotionAnalysisService(repository, settings),
            MotionPreviewService(repository, runtime),
            client,
            http,
        )
        # 종료 순서: 감지 중지 → 진행 중 업로드 정리 → 분석 정리 → HTTP·잠금 해제
        # 아직 접수/저장하지 못한 사진은 로컬에 보존해 다음 기동 때 이어갑니다.
