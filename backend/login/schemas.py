"""login 요청·응답 모델."""

from pydantic import BaseModel, Field
from backend.common.schemas import InputModel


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
