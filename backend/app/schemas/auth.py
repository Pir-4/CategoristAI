from pydantic import BaseModel, ConfigDict, Field

from app.schemas.user import PresentedPassword


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    login: str = Field(min_length=1, max_length=30, title="User login")
    password: PresentedPassword = Field(title="User password")


class TokenResponse(BaseModel):
    """What a page may hold: the short-lived access token, nothing more.

    The refresh token is never part of a body: it travels only as an httpOnly
    cookie the page's scripts cannot read (ADR-0007).
    """

    token_type: str = "bearer"
    access_token: str
