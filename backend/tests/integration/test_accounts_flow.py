"""The /accounts endpoints end to end: ownership, names, partial edits, order.

Every failure is pinned by its `code`, not by its status alone - a 404 that
started meaning something else would otherwise pass unnoticed. The second user
is registered through the real endpoint and creates their own account, so
"another user's account" is genuinely another user's, not a hand-written row.
"""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ErrorCode
from app.models import Account
from tests.helpers import RegisteredUser, auto_test_name
from tests.test_data.ledger import SEED_CURRENCY, SEED_PRODUCT

pytestmark = pytest.mark.asyncio(loop_scope="session")

UNKNOWN_ID = "00000000-0000-0000-0000-000000000000"

RENAMED = "auto_test_renamed"

# Every field of AccountUpdate whose column cannot hold a null, sent as null.
# It must read as "change nothing" - exactly like `{}`. `filing_start` is left
# out: a null there clears it.
ALL_FIELDS_NULL = {
    "name": None,
    "aliases": None,
    "is_active": None,
}


def account_payload(name: str) -> dict:
    return {
        "name": name,
        "institution": "revolut",
        "currency": str(SEED_CURRENCY),
        "product": SEED_PRODUCT,
    }


async def test_two_accounts_may_share_a_name(
    auth_client: AsyncClient, account_factory
):
    """The name is the owner's own label: nothing recognises an Account by
    it, so repeating one never blocks them, on either write path."""
    # Given an account.
    first = await account_factory()

    # When another is created with its name, and a third is renamed to it.
    second = await account_factory(name=first["name"])
    third = await account_factory()
    renamed = await auth_client.patch(
        f"/accounts/{third['id']}", json={"name": first["name"]}
    )

    # Then all three stand, told apart by id alone.
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == second["name"] == first["name"]
    assert len({first["id"], second["id"], third["id"]}) == 3


@pytest.mark.parametrize(
    ("label", "body"),
    [
        # Spaces alone: stripped first, so nothing is left.
        ("blank_name", {"name": "   "}),
        # One more than the column holds: this was a 500 on a rename.
        ("name_of_31_characters", {"name": "x" * 31}),
        # Two characters once stripped: found in too many descriptions.
        ("short_alias", {"aliases": [" ab "]}),
        # Fixed at creation: the Product was validated against it.
        ("institution", {"institution": "revolut"}),
    ],
)
async def test_a_bad_account_edit_is_refused(
    auth_client: AsyncClient, account_factory, label: str, body: dict
):
    """An edit is held to the rules of creation, or a rename would write
    what creating refuses. Creation's own table is
    `test_balance_flow.py::test_a_bad_account_field_is_refused`."""
    # Given an account.
    account = await account_factory()

    # When an edit breaks one rule.
    response = await auth_client.patch(f"/accounts/{account['id']}", json=body)

    # Then it is refused as a bad request, not as a server error.
    assert response.status_code == 422, f"{label}: {response.text}"
    assert response.json()["code"] == ErrorCode.REQUEST_VALIDATION_FAILED


@pytest.mark.parametrize(
    ("label", "target", "body"),
    [
        ("unknown_id", "unknown", {"name": RENAMED}),
        # The lookup must happen even when there is nothing to apply: an
        # empty body is not a licence to skip the ownership check.
        ("unknown_id_with_empty_body", "unknown", {}),
        # Somebody else's account answers exactly like a missing one. A 403
        # would confirm the id exists and make accounts enumerable.
        ("another_users_account", "foreign", {"name": RENAMED}),
    ],
)
async def test_patching_an_account_that_is_not_yours_is_not_found(
    auth_client: AsyncClient,
    register_user,
    label: str,
    target: str,
    body: dict,
):
    """Another user's account answers exactly like a missing one: a 404.

    A 403 would confirm the id exists and make accounts enumerable.
    """
    # Given an account that belongs to another user.
    other: RegisteredUser = await register_user()
    created = await auth_client.post(
        "/accounts",
        json=account_payload(auto_test_name(6)),
        headers=other.headers,
    )
    assert created.status_code == 200, created.text
    account_id = created.json()["id"] if target == "foreign" else UNKNOWN_ID

    # When the caller patches it, or an id that exists nowhere.
    response = await auth_client.patch(f"/accounts/{account_id}", json=body)

    # Then both are not found, with the same code.
    assert response.status_code == 404, f"{label}: {response.text}"
    assert response.json()["code"] == ErrorCode.ACCOUNT_NOT_FOUND


@pytest.mark.parametrize(
    ("label", "body"),
    [("empty_object", {}), ("every_field_null", ALL_FIELDS_NULL)],
)
async def test_an_empty_account_patch_returns_the_account_unchanged(
    auth_client: AsyncClient, account_factory, label: str, body: dict
):
    """Nothing to apply is a 200, not a write of NULLs.

    Naming `name` in `clearable` would push None into a NOT NULL column, so
    the whole response body is compared, not just the status.
    """
    # Given an account.
    account = await account_factory()

    # When a patch with nothing to apply arrives.
    response = await auth_client.patch(f"/accounts/{account['id']}", json=body)

    # Then the account comes back exactly as it was.
    assert response.status_code == 200, f"{label}: {response.text}"
    assert response.json() == account


async def test_the_filing_start_is_kept_until_it_is_cleared(
    auth_client: AsyncClient, account_factory
):
    """The day the owner files from is theirs to set and to take away: only
    an explicit null clears it. An edit of something else that lost it would
    bring years of old history back as work to do."""

    async def stored() -> str | None:
        listed = await auth_client.get("/accounts")
        assert listed.status_code == 200, listed.text
        [each] = listed.json()
        return each["filing_start"]

    # Given an account created with a Filing Start.
    account = await account_factory(filing_start="2027-01-01")
    assert await stored() == "2027-01-01"

    # When something else is edited, then the day stays.
    url = f"/accounts/{account['id']}"
    renamed = await auth_client.patch(url, json={"name": RENAMED})
    assert renamed.status_code == 200, renamed.text
    assert await stored() == "2027-01-01"

    # When it is sent as null, then it is gone.
    cleared = await auth_client.patch(url, json={"filing_start": None})
    assert cleared.status_code == 200, cleared.text
    assert await stored() is None


async def test_listing_accounts_returns_only_the_callers_own(
    auth_client: AsyncClient, account_factory, register_user
):
    """The list is scoped to its caller: another user's account never
    shows up in it."""
    # Given an account of mine and one of another user's.
    mine = await account_factory()
    other: RegisteredUser = await register_user()
    theirs = await auth_client.post(
        "/accounts",
        json=account_payload(auto_test_name(6)),
        headers=other.headers,
    )
    assert theirs.status_code == 200, theirs.text

    # When I list accounts.
    response = await auth_client.get("/accounts")

    # Then mine is there and theirs is not.
    assert response.status_code == 200, response.text
    listed = {account["id"] for account in response.json()}
    assert mine["id"] in listed
    assert theirs.json()["id"] not in listed


async def test_accounts_are_listed_by_name_then_age(
    auth_client: AsyncClient, account_factory, session: AsyncSession
):
    """The list keeps one order: by name whatever its case, and accounts
    sharing a name oldest first, so nothing moves between two visits."""
    # Given accounts whose names differ in case only, among another's,
    # created in none of the orders the list could be mistaken for.
    seeds = [
        ("auto_test_b", 1),
        ("auto_test_a", 4),
        ("AUTO_TEST_A", 3),
        ("auto_test_a", 2),
    ]
    b, newest_a, middle_a, oldest_a = [
        (await account_factory(name=name))["id"] for name, _ in seeds
    ]
    # One transaction, one now(): the ages have to be set apart by hand.
    ages = zip([b, newest_a, middle_a, oldest_a], seeds, strict=True)
    for account_id, (_, year) in ages:
        stored = await session.get_one(Account, UUID(account_id))
        stored.created_at = datetime(2020 + year, 1, 1, tzinfo=UTC)
    await session.flush()

    # When the accounts are listed.
    response = await auth_client.get("/accounts")

    # Then case plays no part, and age settles a shared name.
    assert response.status_code == 200, response.text
    assert [account["id"] for account in response.json()] == [
        oldest_a,
        middle_a,
        newest_a,
        b,
    ]
