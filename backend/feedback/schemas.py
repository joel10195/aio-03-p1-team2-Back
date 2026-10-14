"""feedback 요청·응답 모델."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field
from backend.common.schemas import InputModel


class FeedbackCreate(InputModel):
    rating: Literal["good", "bad"]
    comment: str = Field(default="", max_length=1000)


class FeedbackResponse(BaseModel):
    id: str
    event_id: str
    owner_id: str
    rating: Literal["good", "bad"]
    comment: str
    created_at: datetime
    updated_at: datetime
