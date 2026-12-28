"""Closing and reopening an Account (GLOSSARY: Account).

Closing hides an Account and keeps its history. Each refusal is pinned by its
`code`.

The row lock closing and uploading share is not covered: every test
here runs on one connection, so two transactions cannot race. It was shown by
a local probe instead - an accepted gap.
"""

import pytest
from httpx import AsyncClient

from app.core import ErrorCode, TransactionType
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
