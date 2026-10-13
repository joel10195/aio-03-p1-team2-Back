"""notifications 요청·응답 모델."""

from datetime import datetime
from typing import Literal
from pydantic import BaseModel


class NotificationResponse(BaseModel):
    id: int
    event_id: str
    camera_id: str
    kind: Literal["motion"]
    message: str
    created_at: datetime
    read: bool
