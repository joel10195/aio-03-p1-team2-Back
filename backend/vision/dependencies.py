"""요청에 해당 도메인의 서비스만 전달합니다. 여기서 새 객체를 만들지 않습니다."""

from fastapi import Request

from backend.vision.errors import ApplicationError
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
    return services


def get_motion_run_service(request: Request) -> MotionRunService:
    return motion_services(request).runs


def get_motion_evidence_service(request: Request) -> MotionEvidenceService:
    return motion_services(request).evidence


def get_motion_analysis_service(request: Request) -> MotionAnalysisService:
    return motion_services(request).analyses


def get_motion_preview_service(request: Request) -> MotionPreviewService:
    return motion_services(request).preview
