from typing import Any

from pydantic import BaseModel

from app.core import ErrorCode


class ErrorResponse(BaseModel):
    """One envelope for every error response the API returns.

    `app/api/errors.py` builds every error body through this model, and the
    OpenAPI document declares it as every operation's `default` response, so
    the frontend's generated client is typed by it. Every key is always sent:
    `request_id` and `details` are null when there is none, never missing, so
    neither has a default.
    """

    code: ErrorCode
    message: str
    request_id: str | None
    details: dict[str, Any] | None
