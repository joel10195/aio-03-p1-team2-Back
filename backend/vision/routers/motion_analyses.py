from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from backend.auth import User
from backend.vision.dependencies import get_motion_analysis_service
from backend.vision.models.analyses import (
    AnalysisCreate,
    AnalysisQuestionRead,
    AnalysisRead,
    EventAnalysisRead,
)
from backend.vision.models.common import EventId
from backend.vision.services.motion_analysis_service import MotionAnalysisService

router = APIRouter(prefix="/api/motion", tags=["모션 분석"])


@router.get("/question", response_model=AnalysisQuestionRead)
def get_question(
    user: User,
    service: Annotated[MotionAnalysisService, Depends(get_motion_analysis_service)],
):
    return service.get_question(user.id)


@router.put("/question", response_model=AnalysisQuestionRead)
def save_question(
    payload: AnalysisCreate,
    user: User,
    service: Annotated[MotionAnalysisService, Depends(get_motion_analysis_service)],
):
    # user_id를 본문으로 받지 않고 인증한 사용자 자신의 질문만 저장합니다.
    return service.save_question(user.id, payload.question)


@router.post("/parts/{part_id}/analyses", response_model=AnalysisRead, status_code=202)
def create_analysis(
    part_id: UUID,
    payload: AnalysisCreate,
    user: User,
    service: Annotated[MotionAnalysisService, Depends(get_motion_analysis_service)],
):
    return service.create(str(part_id), user.id, payload.question)


@router.get("/parts/{part_id}/analyses", response_model=list[AnalysisRead])
def list_analyses(
    part_id: UUID,
    user: User,
    service: Annotated[MotionAnalysisService, Depends(get_motion_analysis_service)],
    limit: int = Query(20, ge=1, le=100),
):
    return service.list(str(part_id), user.id, limit)


@router.get("/analyses/{analysis_id}", response_model=AnalysisRead)
def get_analysis(
    analysis_id: UUID,
    user: User,
    service: Annotated[MotionAnalysisService, Depends(get_motion_analysis_service)],
):
    return service.get(str(analysis_id), user.id)


@router.get("/events/{event_id}/analysis", response_model=EventAnalysisRead)
def get_event_analysis(
    event_id: EventId,
    user: User,
    service: Annotated[MotionAnalysisService, Depends(get_motion_analysis_service)],
):
    return service.get_event(event_id, user.id)
