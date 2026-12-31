"""Test helpers: plain functions and types the tests call directly.

Why this module exists rather than living in `conftest.py`: conftest is
pytest's *fixture* file. Pytest imports it by itself, once per directory, and
it is the one module in the suite that is never imported by name. Importing it
anyway loads a second copy under a different module name, so anything defined
at module level - the engine included - then exists twice.

The split the suite follows:

* `tests/conftest.py`   - fixtures and pytest hooks only. Nothing imports it.
* `tests/helpers.py`    - behaviour: functions and types the tests call.
* `tests/test_data/`    - data: payloads, cases, and expected values.
"""

import uuid
from dataclasses import dataclass
from http.cookies import Morsel, SimpleCookie
from uuid import UUID

from httpx import AsyncClient

from tests.test_data.users import REFRESH_COOKIE

# Everything the suite creates carries this prefix, so any row that ever
# escapes the rollback is obvious and findable with one query.
AUTO_TEST_PREFIX = "auto_test_"

# The origin the in-process test client talks to. The `client` fixture puts
# the API prefix after it; a test that must reach a path outside the API
# writes an absolute URL on this origin, which bypasses that prefix.
# https, not http: the refresh cookie is `Secure`, and over http the client
# stores it but never sends it back (ADR-0007).
TEST_ORIGIN = "https://test"


def auto_test_name(width: int = 8) -> str:
    """A unique, greppable name for anything the suite creates."""
    return f"{AUTO_TEST_PREFIX}{uuid.uuid4().hex[:width]}"


def auto_test_login() -> str:
    """A unique login that fits users.login (String(30))."""
    return auto_test_name()


def error_envelope(response) -> dict:
    """The error envelope minus `request_id`, which is unique by design:
    what two refusals are compared on when they must answer alike."""
    return {k: v for k, v in response.json().items() if k != "request_id"}


def auth_headers(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


def refresh_cookie_header(refresh_token: str) -> dict[str, str]:
    """Present one specific refresh token, whatever the client's jar holds.

    An explicit `Cookie` header wins over the jar, so a test can replay an
    old, foreign or expired token without clearing the jar first.
    """
    return {"Cookie": f"{REFRESH_COOKIE}={refresh_token}"}


def refresh_cookie(response) -> Morsel | None:
    """The refresh-token `Set-Cookie` of a response, parsed; None if unset.

    Parsed rather than read from `response.cookies`, which keeps only the
    value: the attributes (HttpOnly, Secure, SameSite, Path, Max-Age) are
    what the tests are about.
    """
    for header in response.headers.get_list("set-cookie"):
        parsed: SimpleCookie = SimpleCookie()
        parsed.load(header)
        if REFRESH_COOKIE in parsed:
            return parsed[REFRESH_COOKIE]
    return None


@dataclass(frozen=True)
class RegisteredUser:
    """Everything a test needs about a user it just created."""

    login: str
    password: str
    user_id: UUID
    access_token: str
    refresh_token: str

    @property
    def headers(self) -> dict[str, str]:
        return auth_headers(self.access_token)


async def create(
    client: AsyncClient, user: RegisteredUser, path: str, **body
) -> dict:
    """What a POST of this user made."""
    response = await client.post(path, json=body, headers=user.headers)
    assert response.is_success, response.text
    return response.json()


async def create_account(
    client: AsyncClient, user: RegisteredUser, **body
) -> UUID:
    """An Account of this user, where `account_factory` has the one of
    `auth_client`. In pounds and without a Filing Start unless told."""
    defaults = {
        "name": auto_test_name(6),
        "institution": "revolut",
        "product": "Current",
        "currency": "GBP",
        "aliases": [],
    }
    account = await create(client, user, "/accounts", **{**defaults, **body})
    return UUID(account["id"])


async def create_category(
    client: AsyncClient, user: RegisteredUser, **body
) -> UUID:
    defaults = {"name": auto_test_name(6)}
    category = await create(client, user, "/categories", **{**defaults, **body})
    return UUID(category["id"])
