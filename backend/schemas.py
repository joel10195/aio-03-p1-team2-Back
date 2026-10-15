"""기존 스키마 import 경로 호환. 모델 정의는 각 기능 폴더에 있습니다."""

from backend.common.schemas import InputModel
from backend.login.schemas import Register, Login, TokenResponse
from backend.notifications.schemas import NotificationResponse
from backend.feedback.schemas import FeedbackCreate, FeedbackResponse

__all__ = [
    "InputModel", "Register", "Login", "TokenResponse",
    "FeedbackCreate", "NotificationResponse", "FeedbackResponse",
]
