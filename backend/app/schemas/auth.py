from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    login: str = Field(min_length=1, max_length=30, title="User login")
    password: str = Field(min_length=5, title="User password")


class TokenResponse(BaseModel):
    token_type: str = "bearer"
    access_token: str
    refresh_token: str


class RefreshTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: str
