"""요청 검증 모델. API 계약은 docs/API_CONTRACT.md와 함께 팀원에게 전달합니다."""

from datetime import datetime
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, AwareDatetime, model_validator


class InputModel(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class Register(InputModel):
    username: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_]+$")
    password: str = Field(min_length=10, max_length=128)


class Login(InputModel):
    username: str
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class CameraCreate(InputModel):
    name: str = Field(min_length=1, max_length=50)


class AwayMode(InputModel):
    away_mode: bool


class MotionCreate(InputModel):
    camera_id: UUID
    # 같은 감지 사건을 재전송할 때도 같은 UUID를 사용합니다.
    client_event_id: UUID
    detected_at: AwareDatetime


class ObjectChange(InputModel):
    object: str = Field(min_length=1, max_length=100)
    change: str = Field(min_length=1, max_length=300)
    verified: bool = False


class AnalysisCreate(InputModel):
    # Gemini 호출 시도 1회당 UUID 1개. 실패 후 새 호출이면 새 UUID입니다.
    attempt_id: UUID
    status: Literal["completed", "failed"]
    latency_ms: int = Field(ge=0, le=3_600_000)
    model: str = Field(default="gemini", min_length=1, max_length=100)
    prompt_version: str = Field(default="v1", min_length=1, max_length=50)
    has_person: bool | None = None
    activity: str | None = Field(default=None, max_length=2000)
    object_changes: list[ObjectChange] = Field(default_factory=list, max_length=20)
    risk_level: Literal["normal", "caution", "danger"] | None = None
    summary: str | None = Field(default=None, max_length=2000)
    error_code: str | None = Field(default=None, max_length=50)
    # 키나 원본 요청 전체를 오류 메시지에 넣지 마세요.
    error_message: str | None = Field(default=None, max_length=500)
    http_status: int | None = Field(default=None, ge=100, le=599)

    @model_validator(mode="after")
    def check_result(self):
        if self.status == "completed" and (
            self.has_person is None or not self.summary or self.risk_level is None
        ):
            raise ValueError(
                "completed에는 has_person, summary, risk_level이 필요합니다."
            )
        if self.status == "failed" and (not self.error_code or not self.error_message):
            raise ValueError("failed에는 error_code, error_message가 필요합니다.")
        if self.status == "completed" and (self.error_code or self.error_message):
            raise ValueError("성공 결과에 오류 정보를 넣을 수 없습니다.")
        if self.status == "failed" and (
            self.has_person is not None
            or self.activity
            or self.object_changes
            or self.risk_level
            or self.summary
        ):
            raise ValueError("실패 결과에 분석 결과를 넣을 수 없습니다.")
        return self


class FeedbackCreate(InputModel):
    rating: Literal["good", "bad"]
    comment: str = Field(default="", max_length=1000)


class CameraResponse(BaseModel):
    id: str
    owner_id: str
    name: str
    away_mode: bool
    created_at: datetime
    last_seen_at: datetime | None = None
    online: bool = False


class CameraCreated(CameraResponse):
    camera_key: str


class ImageInfo(BaseModel):
    id: str
    url: str
    captured_at: datetime


class EventResponse(BaseModel):
    id: str
    owner_id: str
    camera_id: str
    client_event_id: str
    detected_at: datetime
    created_at: datetime
    away_mode_at_detection: bool
    status: Literal["pending", "completed", "failed"]
    analysis: dict | None = None
    images: list[ImageInfo] = Field(default_factory=list)


class NotificationResponse(BaseModel):
    id: int
    event_id: str
    camera_id: str
    kind: Literal["motion", "analysis", "analysis_failed"]
    message: str
    created_at: datetime
    read: bool
    # 외출 모드에서 사람 감지일 때만 true. 스마트폰 전송 자체는 확장 기능입니다.
    alert_eligible: bool


class FeedbackResponse(BaseModel):
    id: str
    event_id: str
    owner_id: str
    rating: Literal["good", "bad"]
    comment: str
    created_at: datetime
    updated_at: datetime
