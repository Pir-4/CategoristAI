from pydantic import BaseModel, ConfigDict, Field

from app.schemas.user import Password


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    login: str = Field(min_length=1, max_length=30, title="User login")
    password: Password = Field(title="User password")


class TokenResponse(BaseModel):
    token_type: str = "bearer"
    access_token: str
    refresh_token: str


class RefreshTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: str
