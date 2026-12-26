"""The auth flow end to end: real HTTP, real database, real bcrypt.

Rejections are asserted on the `code` of the error envelope, never on the
message: several of these endpoints answer with the same HTTP status on
purpose and only the code tells the cases apart.
"""

import time
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from httpx import AsyncClient

from app.core import ErrorCode, settings
from app.core.security import create_access_token
from app.services.token_service import find_refresh_token
from tests.helpers import (
    auth_headers,
    auto_test_login,
    error_envelope,
    refresh_cookie,
    refresh_cookie_header,
)
from tests.test_data.users import (
    DEFAULT_PASSWORD,
    REFRESH_COOKIE_PATH,
    USER_READ_FIELDS,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

FOREIGN_SECRET = "auto_test_secret_that_is_not_ours_0123456789"


async def _login(client: AsyncClient, login: str, password: str):
    return await client.post(
        "/auth/login", json={"login": login, "password": password}
    )


async def _present(client: AsyncClient, path: str, token: str | None):
    """POST to a cookie-authenticated endpoint with exactly this token.

    `None` sends no cookie at all: the jar is emptied first.
    """
    if token is None:
        client.cookies.clear()
        return await client.post(path)
    return await client.post(path, headers=refresh_cookie_header(token))


async def _expire_refresh_token(session, token: str) -> None:
    db_token = await find_refresh_token(session, token)
    assert db_token is not None
    db_token.expires_at = datetime.now(UTC) - timedelta(days=1)
    await session.flush()


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


async def test_register_then_login_yields_a_working_access_token(
    client: AsyncClient, register_user
):
    """One pass over the wiring: register, log in, use the token.

    Registration and login must both start a session, and the access token
    must resolve back to the caller's own profile.
    """
    # 1. Register.
    user = await register_user()

    # 2. Log in: a fresh session starts.
    logged_in = await _login(client, user.login, DEFAULT_PASSWORD)
    assert logged_in.status_code == 200, logged_in.text
    tokens = logged_in.json()
    assert tokens["token_type"] == "bearer"
    # A fresh login must not reuse the token issued at registration.
    cookie = refresh_cookie(logged_in)
    assert cookie is not None
    assert cookie.value != user.refresh_token

    # 3. Use the access token: it resolves to the caller's own profile.
    me = await client.get(
        "/users/me", headers=auth_headers(tokens["access_token"])
    )
    assert me.status_code == 200, me.text
    assert me.json()["login"] == user.login
    assert set(me.json()) == USER_READ_FIELDS


@pytest.mark.parametrize("path", ["/auth/register", "/auth/login"])
async def test_the_refresh_token_is_set_as_a_locked_down_cookie_not_in_the_body(
    client: AsyncClient, register_user, path: str
):
    """The refresh token never reaches the page's scripts (ADR-0007).

    It is the long-lived credential: with rotation, whoever reads it keeps
    the session. So it travels only as an httpOnly cookie, sent back only
    over HTTPS, only by same-site requests and only to the auth endpoints,
    and it lives exactly as long as the token row it names.
    """
    # Given credentials for sign-up, or for a User who already exists.
    if path == "/auth/register":
        payload = {"login": auto_test_login(), "password": DEFAULT_PASSWORD}
    else:
        user = await register_user()
        payload = {"login": user.login, "password": DEFAULT_PASSWORD}

    # When they are sent.
    response = await client.post(path, json=payload)
    assert response.status_code == 200, response.text

    # Then the body holds the access token only...
    assert set(response.json()) == {"token_type", "access_token"}

    # ...and the refresh token is a cookie no script can read.
    cookie = refresh_cookie(response)
    assert cookie is not None
    assert cookie.value
    assert cookie["httponly"] is True
    assert cookie["secure"] is True
    assert cookie["samesite"].lower() == "strict"
    assert cookie["path"] == REFRESH_COOKIE_PATH
    assert (
        int(cookie["max-age"])
        == timedelta(
            days=settings.security.refresh_token_expire_days
        ).total_seconds()
    )


async def test_register_rejects_a_duplicate_login(
    client: AsyncClient, register_user
):
    """A login is registered once: the second attempt is a coded 409."""
    # Given a registered user.
    user = await register_user()

    # When somebody registers the same login again.
    again = await client.post(
        "/auth/register",
        json={"login": user.login, "password": "auto_test_other_password"},
    )

    # Then it is refused as taken.
    assert again.status_code == 409
    assert again.json()["code"] == ErrorCode.LOGIN_ALREADY_TAKEN


# ---------------------------------------------------------------------------
# Login failures must not identify accounts
# ---------------------------------------------------------------------------


async def test_login_failures_are_indistinguishable_by_body_and_timing(
    client: AsyncClient, register_user
):
    """Both login failures must be identical, including how long they take.

    Identical bodies are not enough: returning early on an unknown login
    makes the two cases ~8 ms vs ~233 ms apart, which is a readable account
    enumeration oracle. The bound is far below the real bcrypt cost and far
    above a bare lookup miss, so it fails only if the hashing work is
    actually skipped.
    """
    # Given a registered user.
    user = await register_user()

    # When an unknown login and a wrong password are each timed.
    started = time.perf_counter()
    unknown = await _login(client, auto_test_login(), DEFAULT_PASSWORD)
    unknown_ms = (time.perf_counter() - started) * 1000

    started = time.perf_counter()
    wrong_password = await _login(client, user.login, "auto_test_wrong")
    wrong_password_ms = (time.perf_counter() - started) * 1000

    # Then the two answers are identical, and neither skips the hashing work.
    assert unknown.status_code == wrong_password.status_code == 401
    assert unknown.json()["code"] == ErrorCode.INVALID_CREDENTIALS
    assert error_envelope(unknown) == error_envelope(wrong_password)
    # Nothing in the response may hint at which half was wrong.
    assert error_envelope(unknown)["details"] is None
    assert unknown_ms > 100, (
        f"unknown login answered in {unknown_ms:.1f} ms vs "
        f"{wrong_password_ms:.1f} ms for a wrong password - the bcrypt work "
        "is being skipped, which leaks whether the account exists"
    )


# ---------------------------------------------------------------------------
# /auth/refresh
# ---------------------------------------------------------------------------


async def test_refresh_rotates_the_cookie_and_retires_the_presented_token(
    client: AsyncClient, register_user
):
    """Rotation: the presented token must die as the new one is issued.

    If the old token keeps working, a stolen refresh token stays valid for
    its whole lifetime no matter how often the real client refreshes.
    """
    # 1. Register: the client keeps the refresh cookie, as a browser does.
    user = await register_user()

    # 2. Refresh with what the jar holds: a new cookie replaces the old one,
    #    and the body still carries no refresh token.
    rotated = await client.post("/auth/refresh")
    assert rotated.status_code == 200, rotated.text
    assert set(rotated.json()) == {"token_type", "access_token"}
    new_cookie = refresh_cookie(rotated)
    assert new_cookie is not None
    assert new_cookie.value != user.refresh_token

    # 3. Present the old token again: it is dead.
    reused = await _present(client, "/auth/refresh", user.refresh_token)
    assert reused.status_code == 401
    assert reused.json()["code"] == ErrorCode.REFRESH_TOKEN_INVALID

    # 4. Refresh with the jar again: it now holds the new token, which works.
    # The replacement is usable, so the rejection above is about the old
    # token and not about refresh being broken altogether.
    assert (await client.post("/auth/refresh")).status_code == 200


@pytest.mark.parametrize("case", ["missing", "unknown", "expired"])
async def test_refresh_refuses_a_missing_unknown_or_expired_token(
    client: AsyncClient, register_user, session, case
):
    """An expired refresh token is not an invalid one.

    All are 401, but the client has to tell "you have been logged out" from
    "this token was never yours"; the code is the only thing that carries it.
    No cookie at all is the same refusal as an unknown token.
    """
    expected = {
        "missing": ErrorCode.REFRESH_TOKEN_INVALID,
        "unknown": ErrorCode.REFRESH_TOKEN_INVALID,
        "expired": ErrorCode.TOKEN_EXPIRED,
    }[case]

    # Given no cookie, a token that was never issued, or one that expired.
    token: str | None = None
    if case == "unknown":
        token = "auto_test_never_issued_token"
    elif case == "expired":
        token = (await register_user()).refresh_token
        await _expire_refresh_token(session, token)

    # When it is presented to /auth/refresh.
    response = await _present(client, "/auth/refresh", token)

    # Then each is 401 with its own code.
    assert response.status_code == 401
    assert response.json()["code"] == expected
    assert response.headers["WWW-Authenticate"] == "Bearer"


# ---------------------------------------------------------------------------
# /auth/logout
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("case", ["live", "expired", "unknown", "missing"])
async def test_logout_ends_the_session_whatever_the_cookie_holds(
    client: AsyncClient, register_user, session, case
):
    """Logout needs no access token and never fails.

    The cookie is the proof of the session, so the button works even after
    the access token has expired. Whatever the cookie names - a live token,
    an expired one, nothing the server knows, or no cookie at all - the
    answer is 204 and the browser is told to drop the cookie. A token that
    exists is deleted, expired or not: refusing an expired one would strand
    its row with no way to clean it up.
    """
    # Given a cookie in the state the case names.
    user = await register_user()
    if case == "expired":
        await _expire_refresh_token(session, user.refresh_token)
    token = {
        "live": user.refresh_token,
        "expired": user.refresh_token,
        "unknown": "auto_test_never_issued_token",
        "missing": None,
    }[case]

    # When it is presented to /auth/logout, with no access token.
    response = await _present(client, "/auth/logout", token)

    # Then the answer is an empty 204 that clears the cookie on its path.
    assert response.status_code == 204, response.text
    assert response.content == b""
    cleared = refresh_cookie(response)
    assert cleared is not None
    assert int(cleared["max-age"]) == 0
    assert cleared["path"] == REFRESH_COOKIE_PATH

    # And a token that existed is gone from the table. Read back from the
    # database, not through /auth/refresh: an endpoint that stopped reading
    # the cookie would refuse the token there too, and hide the miss.
    if case in ("live", "expired"):
        assert await find_refresh_token(session, user.refresh_token) is None


# ---------------------------------------------------------------------------
# Bearer token rejections (app/api/dependencies.py)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("case", "expected_status", "expected_code"),
    [
        ("no_header", 401, ErrorCode.HTTP_ERROR),
        ("wrong_scheme", 401, ErrorCode.HTTP_ERROR),
        ("forged_signature", 401, ErrorCode.INVALID_TOKEN),
        ("expired", 401, ErrorCode.TOKEN_EXPIRED),
        ("no_subject", 401, ErrorCode.INVALID_TOKEN),
        ("subject_not_a_uuid", 401, ErrorCode.INVALID_TOKEN),
        ("user_gone", 401, ErrorCode.INVALID_TOKEN),
    ],
)
async def test_bearer_rejections_carry_distinct_codes(
    client: AsyncClient,
    register_user,
    monkeypatch,
    case: str,
    expected_status: int,
    expected_code: ErrorCode,
):
    """Every way of failing authentication answers 401 with a stable code.

    `expired` versus `invalid_token` is the split the client acts on: refresh
    the session, or send the user back to the login screen. The others must
    never become a 500 - a token with no `sub` once reached `UUID(None)`.

    `forged_signature` and `expired` both name a user who really exists, so
    the rejection can only come from the signature or the expiry - not from
    the account being missing. A malformed token is not a separate case here:
    it lands in the same `except jwt.PyJWTError`, and the two are told apart
    at the unit layer instead.
    """
    # Given a token broken in the way the case names.
    headers: dict[str, str] = {}
    if case == "wrong_scheme":
        headers = {"Authorization": "Basic auto_test_not_a_bearer"}
    elif case == "forged_signature":
        real_user = await register_user()
        headers = auth_headers(
            jwt.encode(
                {"sub": str(real_user.user_id)},
                FOREIGN_SECRET,
                algorithm=settings.security.algorithm,
            )
        )
    elif case == "expired":
        real_user = await register_user()
        monkeypatch.setattr(
            settings.security, "access_token_expire_minutes", -1
        )
        headers = auth_headers(
            create_access_token({"sub": str(real_user.user_id)})
        )
        monkeypatch.undo()
    elif case == "no_subject":
        headers = auth_headers(create_access_token({}))
    elif case == "subject_not_a_uuid":
        headers = auth_headers(create_access_token({"sub": "not-a-uuid"}))
    elif case == "user_gone":
        headers = auth_headers(create_access_token({"sub": str(uuid4())}))

    # When it is presented to an authenticated endpoint.
    response = await client.get("/users/me", headers=headers)

    # Then the answer is a 401 envelope with the case's code.
    assert response.status_code == expected_status
    body = response.json()
    assert body["code"] == expected_code
    # An error envelope, not a bare FastAPI `detail`, and no stacktrace.
    assert body["request_id"]
    assert "Traceback" not in body["message"]


# ---------------------------------------------------------------------------
# Validation errors must not echo credentials
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "payload"),
    [
        # `login` missing: pydantic reports loc=("body","login") and puts the
        # *whole body* in `input`, password included.
        ("/auth/register", {"password": "sup3rs3cret"}),
        # The password itself is what failed: the rejected value is the secret.
        ("/auth/register", {"login": "auto_test_x", "password": "sup3"}),
        # Login has no minimum; over bcrypt's 72 bytes is what it refuses.
        ("/auth/login", {"login": "auto_test_x", "password": "s" * 73}),
    ],
)
async def test_validation_error_never_echoes_the_password(
    client: AsyncClient, path: str, payload: dict
):
    """A validation error never echoes the password back.

    Pydantic puts the rejected input in its report, and for these bodies the
    rejected input is the secret. The report must still name the field.
    """
    # Given a body the validator rejects, with a password in it.
    # When it is sent.
    response = await client.post(path, json=payload)

    # Then the error is reported without the password.
    assert response.status_code == 422
    assert response.json()["code"] == ErrorCode.REQUEST_VALIDATION_FAILED
    # A short non-hex secret: it cannot collide with the hex request_id.
    assert payload["password"] not in response.text
    # The report still names the offending field, so it stays actionable.
    assert response.json()["details"]["errors"]
