"""기존 이벤트에 대한 사용자 피드백 라우터."""

from uuid import UUID
from fastapi import APIRouter, Request
from backend.login.services.security import User
from backend.events.dependencies import owned_event
from backend.feedback.schemas import FeedbackCreate, FeedbackResponse

router = APIRouter(tags=["피드백"])


@router.post("/api/events/{event_id}/feedback", response_model=FeedbackResponse)
def feedback(event_id: UUID, payload: FeedbackCreate, request: Request, user: User):
    event = owned_event(request, event_id, user)
    return request.app.state.repo.feedback_repo.feedback(event, user.id, payload)
