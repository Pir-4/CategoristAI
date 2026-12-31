"""A pending payment that a later statement should have and does not.

The Draft asks what became of it, counts with the answer, and carries it out
when it is confirmed. Everything written is rolled back with the surrounding
transaction.
"""

from decimal import Decimal

import pytest
from httpx import AsyncClient

from tests.helpers import error_envelope
from tests.test_data.revolut_cases import (
    ACCOUNT_HEADER,
    account_row,
    to_csv_bytes,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

PENDING_STATE = {"completed": "", "state": "PENDING", "balance": ""}
TOPUP = account_row(
    type_="Topup",
    started="2026-02-01 09:00:00",
    completed="2026-02-01 09:00:00",
    description="Top-up by *0000",
    amount="100.00",
    balance="100.00",
)
PAID = {
    "started": "2026-02-02 10:00:00",
    "description": "Example Fuel",
    "amount": "-20.00",
}
BAKERY = account_row(
    started="2026-02-03 10:00:00",
    completed="2026-02-04 06:00:00",
    description="Example Bakery",
    amount="-19.00",
    balance="81.00",
)
# The same payment, for what was really bought and a moment later.
BOOKED = account_row(
    started="2026-02-02 10:00:09",
    completed="2026-02-04 07:00:00",
    description="Example Fuel",
    amount="-18.50",
    balance="62.50",
)
BOOKS = account_row(
    started="2026-02-05 10:00:00",
    completed="2026-02-06 07:00:00",
    description="Example Books",
    amount="-20.00",
    balance="42.50",
)
NOTE = "Road trip"


async def _upload(client: AsyncClient, account_id: str, *rows: dict) -> dict:
    response = await client.post(
        f"/uploads?account_id={account_id}",
        files={
            "upload_file": (
                "statement.csv",
                to_csv_bytes(ACCOUNT_HEADER, list(rows)),
                "text/csv",
            )
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _confirm(client: AsyncClient, batch_id: str) -> None:
    response = await client.post(
        f"/uploads/{batch_id}/confirm", json={"available_balance": "0.00"}
    )
    assert response.status_code == 200, response.text


async def _asked(client: AsyncClient, batch_id: str) -> list[dict]:
    response = await client.get(f"/uploads/{batch_id}/missing-payments")
    assert response.status_code == 200, response.text
    return response.json()


async def _answer(client: AsyncClient, batch_id: str, payment: str, **body):
    return await client.put(
        f"/uploads/{batch_id}/missing-payments/{payment}", json=body
    )


async def _available(client: AsyncClient, path: str) -> Decimal:
    response = await client.get(path)
    assert response.status_code == 200, response.text
    body = response.json()
    return Decimal(body.get("balance", body)["available"])


async def _history(client: AsyncClient, account_id: str) -> list[dict]:
    response = await client.get(f"/transactions?account_id={account_id}")
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
async def account_id(auth_client: AsyncClient, account_factory) -> str:
    """An Account whose confirmed history has a pending payment."""
    account_id = (await account_factory())["id"]
    first = await _upload(
        auth_client, account_id, TOPUP, account_row(**PAID, **PENDING_STATE)
    )
    await _confirm(auth_client, first["batch_id"])
    return account_id


@pytest.fixture
async def payment(auth_client: AsyncClient, account_id: str) -> dict:
    [payment] = [
        each
        for each in await _history(auth_client, account_id)
        if each["bank_state"] == "pending"
    ]
    return payment


async def test_a_payment_booked_at_another_amount_becomes_one_transaction(
    auth_client: AsyncClient, account_id: str, payment: dict
):
    """The pending payment and the booked one stood side by side for good, and
    the money was counted twice."""
    # 1. Given the owner's own work on the pending payment.
    created = await auth_client.post("/categories", json={"name": "Fuel"})
    assert created.status_code == 200, created.text
    category = created.json()
    filed = await auth_client.patch(
        f"/transactions/{payment['id']}",
        json={
            "category_id": category["id"],
            "note": NOTE,
            "spread": {"months": 12},
        },
    )
    assert filed.status_code == 200, filed.text

    # 2. When a later statement has it at another amount.
    draft = await _upload(auth_client, account_id, TOPUP, BAKERY, BOOKED, BOOKS)
    batch = f"/uploads/{draft['batch_id']}"
    [asked] = await _asked(auth_client, draft["batch_id"])

    # 3. Then the Draft asks, and offers the likeliest Transactions first:
    # the same amount, then the same name, then the closest amount.
    assert asked["transaction"]["id"] == payment["id"]
    assert asked["answer"] == "still_pending"
    names = [each["merchant"] for each in asked["candidates"]]
    assert names == ["Example Books", "Example Fuel", "Example Bakery"]
    assert await _available(auth_client, batch) == Decimal("22.50")

    # 4. When the owner says it is that one, the Draft counts it once.
    same = asked["candidates"][1]["id"]
    answered = await _answer(
        auth_client,
        draft["batch_id"],
        payment["id"],
        answer="same_payment",
        same_as_id=same,
    )
    assert answered.status_code == 204, answered.text
    assert await _available(auth_client, batch) == Decimal("42.50")
    history = await _history(auth_client, account_id)
    assert payment["id"] in [each["id"] for each in history]

    # 5. And confirming leaves the booked one, with the owner's work on it.
    await _confirm(auth_client, draft["batch_id"])
    history = await _history(auth_client, account_id)
    assert payment["id"] not in [each["id"] for each in history]
    [booked] = [each for each in history if each["id"] == same]
    assert Decimal(booked["amount"]) == Decimal("-18.50")
    assert (booked["category_id"], booked["note"], booked["status"]) == (
        category["id"],
        NOTE,
        "categorized",
    )
    assert booked["spread"] == filed.json()["spread"] is not None
    assert await _asked(auth_client, draft["batch_id"]) == []


async def test_a_payment_said_cancelled_counts_again_once_the_bank_books_it(
    auth_client: AsyncClient, account_id: str, payment: dict
):
    # 1. Given a payment the owner says was cancelled.
    draft = await _upload(auth_client, account_id, TOPUP, BAKERY)
    answered = await _answer(
        auth_client, draft["batch_id"], payment["id"], answer="cancelled"
    )
    assert answered.status_code == 204, answered.text
    batch = f"/uploads/{draft['batch_id']}"
    assert await _available(auth_client, batch) == Decimal("81.00")

    # 2. When the Draft is confirmed, it moved no money, and is still there.
    await _confirm(auth_client, draft["batch_id"])
    balance = f"/accounts/{account_id}/balance"
    assert await _available(auth_client, balance) == Decimal("81.00")
    states = {
        each["id"]: each["bank_state"]
        for each in await _history(auth_client, account_id)
    }
    assert states[payment["id"]] == "reverted"

    # 3. And when the bank books it after all, the bank is right.
    booked = account_row(
        **PAID, completed="2026-02-05 06:00:00", balance="61.00"
    )
    later = await _upload(auth_client, account_id, booked)
    assert later["counters"]["updated"] == 1
    await _confirm(auth_client, later["batch_id"])
    assert await _available(auth_client, balance) == Decimal("61.00")


@pytest.mark.parametrize(
    "rows",
    [
        pytest.param(
            [TOPUP, BAKERY, account_row(**PAID, **PENDING_STATE)],
            id="the_file_has_it",
        ),
        pytest.param([BAKERY], id="the_file_begins_later"),
        # Cut by the day of booking, a file has purchases from before it.
        pytest.param(
            [
                account_row(
                    started="2026-02-01 10:00:00",
                    completed="2026-02-03 06:00:00",
                    amount="-1.00",
                    balance="99.00",
                ),
                BAKERY,
            ],
            id="the_file_begins_with_later_bookings",
        ),
        pytest.param([TOPUP], id="the_file_ends_earlier"),
    ],
)
async def test_a_payment_a_file_has_or_does_not_cover_is_not_asked_about(
    auth_client: AsyncClient,
    account_id: str,
    rows: list[dict],
):
    draft = await _upload(auth_client, account_id, *rows)
    assert await _asked(auth_client, draft["batch_id"]) == []


async def test_a_discarded_draft_leaves_the_payment_pending(
    auth_client: AsyncClient, account_id: str, payment: dict
):
    draft = await _upload(auth_client, account_id, TOPUP, BAKERY, BOOKED)
    [asked] = await _asked(auth_client, draft["batch_id"])
    await _answer(
        auth_client,
        draft["batch_id"],
        payment["id"],
        answer="same_payment",
        same_as_id=asked["candidates"][0]["id"],
    )

    discarded = await auth_client.delete(f"/uploads/{draft['batch_id']}")

    assert discarded.status_code == 200, discarded.text
    balance = f"/accounts/{account_id}/balance"
    assert await _available(auth_client, balance) == Decimal("80.00")


async def test_one_transaction_is_offered_to_one_payment(
    auth_client: AsyncClient, account_factory
):
    """Two pending payments said to be the same Transaction would lose one."""
    account_id = (await account_factory())["id"]
    pending = account_row(**PAID, **PENDING_STATE)
    first = await _upload(auth_client, account_id, TOPUP, pending, pending)
    await _confirm(auth_client, first["batch_id"])
    draft = await _upload(auth_client, account_id, TOPUP, BAKERY, BOOKED)
    one, two = await _asked(auth_client, draft["batch_id"])
    choice = {
        "answer": "same_payment",
        "same_as_id": one["candidates"][0]["id"],
    }

    taken = await _answer(
        auth_client, draft["batch_id"], one["transaction"]["id"], **choice
    )
    again = await _answer(
        auth_client, draft["batch_id"], two["transaction"]["id"], **choice
    )

    assert taken.status_code == 204, taken.text
    assert again.status_code == 422, again.text
    assert error_envelope(again)["code"] == "same_payment_not_found"


async def test_a_draft_answers_only_for_what_it_asks(
    auth_client: AsyncClient, account_id: str, payment: dict
):
    """A payment the file has is not one to cancel, and a confirmed Batch is
    history."""
    known = await _upload(
        auth_client, account_id, TOPUP, account_row(**PAID, **PENDING_STATE)
    )
    unasked = await _answer(
        auth_client, known["batch_id"], payment["id"], answer="cancelled"
    )
    await _confirm(auth_client, known["batch_id"])
    late = await _answer(
        auth_client, known["batch_id"], payment["id"], answer="cancelled"
    )

    assert unasked.status_code == 404, unasked.text
    assert error_envelope(unasked)["code"] == "missing_payment_not_found"
    assert late.status_code == 409, late.text
    assert error_envelope(late)["code"] == "batch_already_confirmed"
