"""조회에는 요청별 JWT, 저장·작업자에는 서버 클라이언트를 전달합니다."""

from fastapi import Request

from backend.vision.composition import MotionServices
from backend.vision.errors import ApplicationError
from backend.vision.repositories.motion_repository import MotionRepository
from backend.vision.repositories.supabase_client import motion_client
from backend.vision.services.motion_analysis_service import MotionAnalysisService
from backend.vision.services.motion_evidence_service import MotionEvidenceService
from backend.vision.services.motion_preview_service import MotionPreviewService
from backend.vision.services.motion_run_service import MotionRunService


def motion_services(request: Request):
    services = request.app.state.motion
    if services is None:
        raise ApplicationError(
            "VISION_UNAVAILABLE", "비전 Supabase 연결 설정이 필요합니다.", 503
        )
    # 인증은 각 라우터의 User 의존성이 수행합니다. 공유 SDK/HTTP 헤더를 수정하지 않습니다.
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        # 미리보기 전용 ticket 요청은 라우터에서 검증한 owner_id로 조회합니다.
        return services
    reader = motion_client(request.app.state.settings, services.http, token=token)
    repository = MotionRepository(services.client, reader)
    return MotionServices(
        MotionRunService(repository, services.runs.runtime, lock=services.runs._lock),
        MotionEvidenceService(repository, services.evidence.files),
        MotionAnalysisService(repository, request.app.state.settings),
        MotionPreviewService(repository, services.preview.runtime),
        services.client,
        services.http,
    )


def get_motion_run_service(request: Request) -> MotionRunService:
    return motion_services(request).runs


def get_motion_evidence_service(request: Request) -> MotionEvidenceService:
    return motion_services(request).evidence


def get_motion_analysis_service(request: Request) -> MotionAnalysisService:
    return motion_services(request).analyses


def get_motion_preview_service(request: Request) -> MotionPreviewService:
    return motion_services(request).preview
