"""Closing, reopening and deleting an Account (GLOSSARY: Account).

Closing hides an Account and keeps its history; deleting undoes one created
by mistake. Each refusal is pinned by its `code`.

The row lock that closing, deleting, uploading, confirming and discarding
share is not covered: every test here runs on one connection, so two
transactions cannot race. It was shown by local probes instead - an accepted
gap.
"""

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ErrorCode, TransactionType
from app.models import Transaction
from tests.helpers import RegisteredUser, auto_test_name
from tests.test_data.golden import golden_file
from tests.test_data.revolut_cases import (
    ACCOUNT_HEADER,
    account_row,
    to_csv_bytes,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

STATEMENT = golden_file("weekly_statement", "statement.csv").content


async def _upload(
    auth_client: AsyncClient, account_id: str, content: bytes = STATEMENT
):
    return await auth_client.post(
        f"/uploads?account_id={account_id}",
        files={"upload_file": ("statement.csv", content, "text/csv")},
    )


async def _draft(auth_client: AsyncClient, account_id: str) -> str:
    response = await _upload(auth_client, account_id)
    assert response.status_code == 200, response.text
    return response.json()["batch_id"]


async def _set_active(
    auth_client: AsyncClient, account_id: str, is_active: bool
):
    return await auth_client.patch(
        f"/accounts/{account_id}", json={"is_active": is_active}
    )


async def test_an_account_says_which_draft_it_has_open(
    auth_client: AsyncClient, account_factory
):
    """The owner finds a Draft from the account it is on, without its id; one
    already dealt with is no longer offered."""
    # Given three accounts, two of them with a draft open.
    first, second, idle = [await account_factory() for _ in range(3)]
    first_draft = await _draft(auth_client, first["id"])
    second_draft = await _draft(auth_client, second["id"])

    async def drafts() -> dict[str, str | None]:
        listed = await auth_client.get("/accounts")
        assert listed.status_code == 200, listed.text
        return {each["id"]: each["draft_batch_id"] for each in listed.json()}

    # When the accounts are listed.
    # Then each names its own draft, or none.
    assert await drafts() == {
        first["id"]: first_draft,
        second["id"]: second_draft,
        idle["id"]: None,
    }
    # And so does the answer to an edit.
    edited = await auth_client.patch(
        f"/accounts/{first['id']}", json={"name": auto_test_name()}
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["draft_batch_id"] == first_draft

    # And once one is confirmed and the other discarded, none is left.
    confirmed = await auth_client.post(
        f"/uploads/{first_draft}/confirm", json={"available_balance": "0.00"}
    )
    assert confirmed.status_code == 200, confirmed.text
    discarded = await auth_client.delete(f"/uploads/{second_draft}")
    assert discarded.status_code == 200, discarded.text
    assert set((await drafts()).values()) == {None}


async def test_an_account_with_an_open_draft_cannot_be_closed(
    auth_client: AsyncClient, account_factory
):
    """The Draft would be stranded on an account the owner stops looking at."""
    # Given an account with a draft open.
    account = await account_factory()
    batch_id = await _draft(auth_client, account["id"])

    # When it is closed.
    refused = await _set_active(auth_client, account["id"], False)

    # Then it is refused, naming the draft to go and deal with.
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == ErrorCode.ACCOUNT_HAS_OPEN_DRAFT
    assert refused.json()["details"]["batch_id"] == batch_id

    # And once the draft is confirmed, closing works: history is no obstacle.
    confirmed = await auth_client.post(
        f"/uploads/{batch_id}/confirm", json={"available_balance": "0.00"}
    )
    assert confirmed.status_code == 200, confirmed.text
    closed = await _set_active(auth_client, account["id"], False)
    assert closed.status_code == 200, closed.text
    assert closed.json()["is_active"] is False


async def test_a_closed_account_takes_uploads_again_only_once_reopened(
    auth_client: AsyncClient, account_factory
):
    """Nothing is added to an account its owner considers finished, and
    closing is never a decision they regret."""
    # Given a closed account.
    account = await account_factory()
    closed = await _set_active(auth_client, account["id"], False)
    assert closed.status_code == 200, closed.text

    # When a statement is uploaded to it.
    refused = await _upload(auth_client, account["id"])

    # Then it is refused.
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == ErrorCode.ACCOUNT_CLOSED

    # And accepted once the account is reopened.
    reopened = await _set_active(auth_client, account["id"], True)
    assert reopened.status_code == 200, reopened.text
    await _draft(auth_client, account["id"])


async def test_a_transfer_to_a_closed_account_is_still_internal(
    auth_client: AsyncClient, account_factory
):
    """An old statement imports the same way after its other end was closed;
    leaving closed accounts out would turn past transfers into spending."""
    # Given a closed account known by an alias, and an open one.
    pocket = await account_factory(aliases=["Example Pocket"])
    closed = await _set_active(auth_client, pocket["id"], False)
    assert closed.status_code == 200, closed.text
    account = await account_factory()

    # When a statement of the open one names the closed one.
    uploaded = await _upload(
        auth_client,
        account["id"],
        to_csv_bytes(
            ACCOUNT_HEADER,
            [
                account_row(
                    type_="Transfer",
                    description="Transfer to Example Pocket",
                    amount="-20.00",
                )
            ],
        ),
    )

    # Then the transfer is internal.
    assert uploaded.status_code == 200, uploaded.text
    [transfer] = uploaded.json()["transactions"]
    assert transfer["transaction_type"] == TransactionType.INTERNAL_TRANSFER


async def test_a_mistaken_account_is_deleted_with_its_opening_balance(
    auth_client: AsyncClient, account_factory, session: AsyncSession
):
    """A wrong currency or Product is not permanent, and a trial upload that
    was thrown away does not make it so."""
    # Given an account with an opening balance and a discarded draft.
    account = await account_factory(
        opening_balance="250.00", opening_balance_date="2026-01-01"
    )
    batch_id = await _draft(auth_client, account["id"])
    discarded = await auth_client.delete(f"/uploads/{batch_id}")
    assert discarded.status_code == 200, discarded.text

    # When it is deleted.
    deleted = await auth_client.delete(f"/accounts/{account['id']}")

    # Then it is gone from the list, and nothing of it is left behind.
    assert deleted.status_code == 204, deleted.text
    listed = await auth_client.get("/accounts")
    assert listed.json() == []
    left = await session.scalar(
        select(func.count())
        .select_from(Transaction)
        .where(Transaction.account_id == account["id"])
    )
    assert left == 0


@pytest.mark.parametrize("batch", ["draft", "confirmed"])
async def test_an_account_with_uploads_cannot_be_deleted(
    auth_client: AsyncClient, account_factory, batch: str
):
    """History is never lost to a misclick: such an account is closed."""
    # Given an account with one upload, a draft or already history.
    account = await account_factory()
    batch_id = await _draft(auth_client, account["id"])
    if batch == "confirmed":
        confirmed = await auth_client.post(
            f"/uploads/{batch_id}/confirm", json={"available_balance": "0.00"}
        )
        assert confirmed.status_code == 200, confirmed.text

    # When it is deleted.
    refused = await auth_client.delete(f"/accounts/{account['id']}")

    # Then it is refused, and the account is still there.
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == ErrorCode.ACCOUNT_HAS_UPLOADS
    listed = await auth_client.get("/accounts")
    assert [each["id"] for each in listed.json()] == [account["id"]]


async def test_another_users_account_cannot_be_deleted(
    auth_client: AsyncClient, account_factory, register_user
):
    """It answers like a missing one: a 403 would confirm the id exists."""
    # Given an account of mine.
    account = await account_factory()

    # When another user deletes it.
    other: RegisteredUser = await register_user()
    response = await auth_client.delete(
        f"/accounts/{account['id']}", headers=other.headers
    )

    # Then it is not found, and mine is still there.
    assert response.status_code == 404, response.text
    assert response.json()["code"] == ErrorCode.ACCOUNT_NOT_FOUND
    listed = await auth_client.get("/accounts")
    assert [each["id"] for each in listed.json()] == [account["id"]]
