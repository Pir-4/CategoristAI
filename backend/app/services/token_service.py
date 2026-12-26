"""Refresh token lifecycle.

The refresh token *is* the primary key of the row, so there is no jti to log.
Every line here therefore identifies a token by ``token_fp`` - the truncated
SHA-256 from ``app.core.logging.fingerprint``. It correlates issue -> use ->
revoke across the logs and cannot be turned back into the secret.
"""

from datetime import UTC, datetime
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import (
    create_refresh_token,
    create_token_expires_at,
    fingerprint,
)
from app.core.exceptions import InvalidRefreshTokenError, TokenExpiredError
from app.models import RefreshToken

logger = structlog.get_logger(__name__)


async def save_refresh_token(session: AsyncSession, user_id: UUID) -> str:
    new_token = RefreshToken(
        token=create_refresh_token(),
        user_id=user_id,
        expires_at=create_token_expires_at(),
    )
    session.add(new_token)
    await session.commit()
    await session.refresh(new_token)
    logger.info(
        "auth.refresh_token.issued",
        user_id=str(user_id),
        token_fp=fingerprint(new_token.token),
        expires_at=new_token.expires_at.isoformat(),
    )
    return new_token.token


async def find_refresh_token(
    session: AsyncSession, token: str
) -> RefreshToken | None:
    db_token = await session.get(RefreshToken, token)
    logger.debug(
        "auth.refresh_token.lookup",
        token_fp=fingerprint(token),
        found=db_token is not None,
    )
    return db_token


async def require_refresh_token(
    session: AsyncSession, token: str | None
) -> RefreshToken:
    """Return a usable refresh token or raise.

    Every rejection is the caller's problem, not a bug: no token at all (the
    cookie is missing), an unknown one (never issued, already rotated, or
    logged out) and an expired one. The first two are the same refusal; an
    expired token gets its own code so the client knows why it must re-login.
    """
    if token is None:
        error = InvalidRefreshTokenError()
        logger.warning(
            "auth.refresh_token.rejected",
            reason="missing",
            **error.log_fields(),
        )
        raise error

    token_fp = fingerprint(token)
    db_token = await find_refresh_token(session, token)

    if db_token is None:
        error = InvalidRefreshTokenError()
        logger.warning(
            "auth.refresh_token.rejected",
            reason="unknown",
            token_fp=token_fp,
            **error.log_fields(),
        )
        raise error

    if db_token.expires_at < datetime.now(UTC):
        error = TokenExpiredError()
        logger.warning(
            "auth.refresh_token.rejected",
            reason="expired",
            token_fp=token_fp,
            user_id=str(db_token.user_id),
            expires_at=db_token.expires_at.isoformat(),
            **error.log_fields(),
        )
        raise error

    return db_token


async def delete_refresh_token(session: AsyncSession, token: RefreshToken):
    token_fp = fingerprint(token.token)
    user_id = str(token.user_id)
    await session.delete(token)
    await session.commit()
    logger.info(
        "auth.refresh_token.revoked",
        user_id=user_id,
        token_fp=token_fp,
    )


async def revoke_refresh_token(
    session: AsyncSession, token: str | None
) -> None:
    """End the session the token names, if there is one; never refuse.

    Logout is idempotent (ADR-0007): a missing cookie or a token the server
    does not know ends in the same place as a real logout, so neither is an
    error, and only the log tells the outcomes apart. Expiry is deliberately
    ignored, unlike `require_refresh_token`: the point is to remove the row,
    and refusing an expired token would strand it in the table forever.

    There is no ownership check: the token comes from an httpOnly cookie, and
    a page cannot present another User's cookie.
    """
    if token is None:
        logger.info("auth.logout.skipped", reason="no_cookie")
        return

    token_fp = fingerprint(token)
    db_token = await find_refresh_token(session, token)
    if db_token is None:
        logger.info("auth.logout.skipped", reason="unknown", token_fp=token_fp)
        return

    # No access token on this request, so nothing bound the caller yet.
    structlog.contextvars.bind_contextvars(user_id=str(db_token.user_id))
    await delete_refresh_token(session, db_token)
    logger.info("auth.logout.completed", token_fp=token_fp)
