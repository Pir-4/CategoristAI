from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic_core import PydanticCustomError

from app.core import BCRYPT_MAX_PASSWORD_BYTES


def _fits_bcrypt(password: str) -> str:
    # Bytes, not characters: a 37-character Cyrillic password is 74 bytes, and
    # a `max_length` on the string would let it through to the hash.
    if len(password.encode("utf-8")) > BCRYPT_MAX_PASSWORD_BYTES:
        raise PydanticCustomError(
            "password_too_long",
            "Password must be at most {max_bytes} bytes in UTF-8",
            {"max_bytes": BCRYPT_MAX_PASSWORD_BYTES},
        )
    return password


# Every schema that accepts a password uses this one type, so the rules a
# password must meet cannot drift between sign-up, login and update.
Password = Annotated[
    str,
    Field(min_length=5),
    AfterValidator(_fits_bcrypt),
]


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    login: str = Field(min_length=1, max_length=30, title="User login")
    password: Password = Field(title="User password")


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(..., title="User ID", description="UUID v4")
    login: str = Field(min_length=1, max_length=30, title="User login")
    created_at: datetime = Field(...)


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    login: str | None = Field(
        min_length=1, max_length=30, title="User login", default=None
    )
    password: Password | None = Field(default=None, title="User password")
