from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .common import RequestModel

DEFAULT_ANALYSIS_QUESTION = "사진에서 사람이 움직이는 모습이 확인되나요?"


class AnalysisCreate(RequestModel):
    question: str = Field(min_length=1, max_length=4000)

    @field_validator("question")
    @classmethod
    def validate_question(cls, question: str) -> str:
        if not question.strip():
            raise ValueError("분석 질문은 공백일 수 없습니다.")
        return question


class AnalysisResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    # true는 질문 조건이 해당 묶음 또는 사건의 분석 근거에서 확인됐다는 뜻입니다.
    matched: bool
    analysis: str = Field(min_length=1, max_length=2000)

    @field_validator("analysis")
    @classmethod
    def validate_analysis(cls, analysis: str) -> str:
        if not analysis.strip():
            raise ValueError("분석 내용은 공백일 수 없습니다.")
        return analysis.strip()


class AnalysisQuestionRead(BaseModel):
    question: str
    # 아직 저장하지 않은 사용자는 서버 기본 질문과 NULL을 받습니다.
    updated_at: datetime | None = None


class AnalysisRead(BaseModel):
    id: str
    part_id: str
    origin: Literal["auto", "manual"]
    question: str
    model_name: str
    status: Literal["queued", "running", "succeeded", "failed"]
    result: AnalysisResult | None = None
    error_message: str | None = None
    created_at: datetime
    finished_at: datetime | None = None
    latency_ms: int | None = None


class EventAnalysisRead(BaseModel):
    event_id: str
    status: Literal[
        "collecting", "waiting", "interrupted", "running", "succeeded", "failed"
    ]
    # part는 한 묶음 결과 재사용, synthesis는 모든 묶음의 결과를 종합한 분석입니다.
    basis: Literal["part", "synthesis"] | None = None
    analysis_id: str | None = None
    question: str | None = None
    model_name: str | None = None
    result: AnalysisResult | None = None
    error_message: str | None = None
    created_at: datetime | None = None
    finished_at: datetime | None = None
    latency_ms: int | None = None
