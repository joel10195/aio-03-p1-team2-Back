from uuid import UUID
from fastapi import APIRouter, Request
from backend.auth import User, owned_event
from backend.schemas import FeedbackCreate, FeedbackResponse

router = APIRouter(tags=["피드백"])


@router.post("/api/events/{event_id}/feedback", response_model=FeedbackResponse)
def feedback(event_id: UUID, payload: FeedbackCreate, request: Request, user: User):
    event = owned_event(request, event_id, user)
    return request.app.state.repo.feedback(event, user.id, payload)
