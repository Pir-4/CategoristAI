import time
from datetime import timedelta
from typing import Annotated

import structlog
from fastapi import Cookie, Depends, Response, status
from fastapi.routing import APIRouter

from app.core import (
    API_V1,
    AsyncSession,
    burn_password_time_async,
    create_access_token,
    elapsed_ms,
    fingerprint,
    get_session,
    settings,
    verify_password_async,
)
from app.core.exceptions import (
    InvalidCredentialsError,
    LoginAlreadyTakenError,
)
from app.schemas import (
    LoginRequest,
    TokenResponse,
    UserCreate,
)
from app.services.token_service import (
    delete_refresh_token,
    require_refresh_token,
    revoke_refresh_token,
    save_refresh_token,
)
from app.services.user_service import (
    create_user as svc_create_user,
)
from app.services.user_service import (
    get_user_by_login as svc_get_user_by_login,
)

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

# The refresh token lives in this cookie and in no body (ADR-0007).
REFRESH_COOKIE = "refresh_token"
# Sent back only to the auth endpoints, not with every API call.
REFRESH_COOKIE_PATH = f"{API_V1}{router.prefix}"

# The cookie the browser holds, read by name. `None` when there is none.
# Kept out of the OpenAPI document: the browser sends it by itself and a page
# cannot set it, so a generated client must not offer it as a parameter.
RefreshCookie = Annotated[
    str | None, Cookie(alias=REFRESH_COOKIE, include_in_schema=False)
]


def _write_refresh_cookie(response: Response, value: str, max_age: int) -> None:
    """The one place the refresh cookie's attributes are written.

    `HttpOnly`: no script reads it. `Secure`, always, with no setting to turn
    it off - a switch is how an insecure cookie one day reaches the deployed
    app; browsers accept a `Secure` cookie from http://localhost. `Strict`:
    another site cannot make the browser send it. Clearing goes through here
    too, because a browser drops a cookie only when path and flags match the
    ones it was set with.
    """
    response.set_cookie(
        REFRESH_COOKIE,
        value,
        max_age=max_age,
        path=REFRESH_COOKIE_PATH,
        secure=True,
        httponly=True,
        samesite="strict",
    )


def _set_refresh_cookie(response: Response, token: str) -> None:
    # Max-Age matches the token row, so the cookie and the token it names
    # expire together; each rotation starts the lifetime again.
    lifetime = timedelta(days=settings.security.refresh_token_expire_days)
    _write_refresh_cookie(response, token, int(lifetime.total_seconds()))


def _clear_refresh_cookie(response: Response) -> None:
    _write_refresh_cookie(response, "", max_age=0)


@router.post("/register")
async def register_user(
    user: UserCreate,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    started = time.perf_counter()
    logger.info("auth.register.started", login=user.login)

    existing = await svc_get_user_by_login(session, login=user.login)
    if existing:
        error = LoginAlreadyTakenError(login=user.login)
        logger.warning(
            "auth.register.rejected",
            duration_ms=elapsed_ms(started),
            **error.log_fields(),
        )
        raise error

    new_user = await svc_create_user(session=session, data=user)
    structlog.contextvars.bind_contextvars(user_id=str(new_user.id))

    access_token = create_access_token({"sub": str(new_user.id)})
    refresh_token = await save_refresh_token(session, new_user.id)
    _set_refresh_cookie(response, refresh_token)
    logger.info(
        "auth.register.completed",
        user_id=str(new_user.id),
        login=new_user.login,
        duration_ms=elapsed_ms(started),
    )
    return TokenResponse(access_token=access_token)


@router.post("/login")
async def login_user(
    r_login: LoginRequest,
    response: Response,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    """Authenticate a user.

    The response is deliberately identical for "no such login" and "wrong
    password" - anything else is a user-enumeration oracle. That includes how
    long it takes: the unknown-login branch burns the same bcrypt time rather
    than returning early. The *log* is specific, because the log is ours:
    `reason` tells the two apart.
    """
    started = time.perf_counter()
    logger.info("auth.login.started", login=r_login.login)

    user = await svc_get_user_by_login(session, login=r_login.login)
    if not user:
        # Pay the bcrypt cost we would have paid for a real account, so the
        # two failures cannot be told apart by response time either.
        await burn_password_time_async()
        logger.warning(
            "auth.login.failed",
            login=r_login.login,
            reason="user_unknown",
            duration_ms=elapsed_ms(started),
            **InvalidCredentialsError().log_fields(),
        )
        raise InvalidCredentialsError()

    if not await verify_password_async(r_login.password, user.hashed_password):
        logger.warning(
            "auth.login.failed",
            login=r_login.login,
            user_id=str(user.id),
            reason="bad_password",
            duration_ms=elapsed_ms(started),
            **InvalidCredentialsError().log_fields(),
        )
        raise InvalidCredentialsError()

    structlog.contextvars.bind_contextvars(user_id=str(user.id))
    access_token = create_access_token({"sub": str(user.id)})
    refresh_token = await save_refresh_token(session, user.id)
    _set_refresh_cookie(response, refresh_token)
    logger.info(
        "auth.login.succeeded",
        user_id=str(user.id),
        login=user.login,
        duration_ms=elapsed_ms(started),
    )
    return TokenResponse(access_token=access_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout_user(
    presented: RefreshCookie = None,
    session: AsyncSession = Depends(get_session),
) -> Response:
    """End the session the refresh cookie names, and drop the cookie.

    No access token is required: the cookie is the proof of the session, so
    logging out works even after the access token has expired. Idempotent -
    204 whatever the cookie held, or if there was none (ADR-0007).
    """
    await revoke_refresh_token(session, presented)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    _clear_refresh_cookie(response)
    return response


@router.post("/refresh")
async def refresh_token(
    response: Response,
    presented: RefreshCookie = None,
    session: AsyncSession = Depends(get_session),
) -> TokenResponse:
    started = time.perf_counter()
    presented_fp = fingerprint(presented) if presented is not None else None
    logger.info("auth.refresh.started", token_fp=presented_fp)

    db_rf_token = await require_refresh_token(session, presented)
    user_id = db_rf_token.user_id
    structlog.contextvars.bind_contextvars(user_id=str(user_id))

    # Rotation: the presented token dies before the new one is handed out.
    await delete_refresh_token(session, db_rf_token)
    new_refresh_token = await save_refresh_token(session, user_id)
    access_token = create_access_token({"sub": str(user_id)})
    _set_refresh_cookie(response, new_refresh_token)

    logger.info(
        "auth.refresh.completed",
        user_id=str(user_id),
        rotated_from_fp=presented_fp,
        rotated_to_fp=fingerprint(new_refresh_token),
        duration_ms=elapsed_ms(started),
    )
    return TokenResponse(access_token=access_token)
