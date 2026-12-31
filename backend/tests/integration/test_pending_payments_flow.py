"""A pending card payment, and the later statement that says what became of it.

The payment is stored from the first statement on, so the second one brings
it as a row the account already holds. Everything written is rolled back with
the surrounding transaction.
"""

from decimal import Decimal

import pytest
from httpx import AsyncClient

from tests.helpers import auto_test_name
from tests.test_data.revolut_cases import (
    ACCOUNT_HEADER,
    account_row,
    to_csv_bytes,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

TOPUP = account_row(
    type_="Topup",
    started="2026-02-01 09:00:00",
    completed="2026-02-01 09:00:00",
    description="Top-up by *0000",
    amount="100.00",
    balance="100.00",
)
SHOP = "Example Shop"
PAID = {
    "started": "2026-02-02 10:00:00",
    "description": SHOP,
    "amount": "-20.00",
}
BOOKED_AT = "2026-02-04 06:00:00"
NOTE = "Lunch in town"

PENDING = to_csv_bytes(
    ACCOUNT_HEADER,
    [TOPUP, account_row(**PAID, completed="", state="PENDING", balance="")],
)


def _later_statement(**payment: str) -> bytes:
    """The payment in its final state, as row 3. The row before it is new and
    booked in the same second, as banks book card payments: only the order of
    this file says which of the two came first."""
    return to_csv_bytes(
        ACCOUNT_HEADER,
        [
            TOPUP,
            account_row(
                started="2026-02-03 10:00:00",
                completed=BOOKED_AT,
                description="Example Bakery",
                amount="-10.00",
                balance="90.00",
            ),
            account_row(**PAID, **payment),
        ],
    )


SETTLED = _later_statement(
    completed=BOOKED_AT, state="COMPLETED", balance="70.00"
)
REVERTED = _later_statement(completed="", state="REVERTED", balance="")


async def _upload(client: AsyncClient, account_id: str, content: bytes):
    response = await client.post(
        f"/uploads?account_id={account_id}",
        files={"upload_file": ("statement.csv", content, "text/csv")},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _confirm(client: AsyncClient, batch_id: str) -> None:
    response = await client.post(
        f"/uploads/{batch_id}/confirm", json={"available_balance": "0.00"}
    )
    assert response.status_code == 200, response.text


async def _balance(client: AsyncClient, account_id: str):
    response = await client.get(f"/accounts/{account_id}/balance")
    assert response.status_code == 200, response.text
    body = response.json()
    return Decimal(body["booked"]), Decimal(body["available"])


async def _payment(client: AsyncClient, account_id: str) -> dict:
    """The one Transaction the payment is, however many files named it."""
    response = await client.get("/transactions?account_id=" + account_id)
    assert response.status_code == 200, response.text
    [payment] = [t for t in response.json() if t["merchant"] == SHOP]
    return payment


@pytest.mark.parametrize(
    ("statement", "worth", "listed"),
    [
        # Booked in the same second as the new row, and after it in the file.
        pytest.param(
            SETTLED,
            Decimal("70.00"),
            [(3, "settled", True), (2, "settled", False)],
            id="booked",
        ),
        # Never booked, so it goes by the day it was started.
        pytest.param(
            REVERTED,
            Decimal("90.00"),
            [(2, "settled", False), (3, "reverted", True)],
            id="cancelled",
        ),
    ],
)
async def test_a_later_statement_says_what_became_of_a_pending_payment(
    auth_client: AsyncClient,
    account_factory,
    statement: bytes,
    worth: Decimal,
    listed: list[tuple[int, str, bool]],
):
    """Regression: the later row was a duplicate and nothing more, so the
    payment stayed pending for good. Booked, it kept the Booked Balance off;
    cancelled, it kept the Available one short of money that never left."""
    # 1. Given a confirmed statement with a pending payment, already filed,
    # covering several months and with a Note.
    account_id = (await account_factory())["id"]
    first = await _upload(auth_client, account_id, PENDING)
    await _confirm(auth_client, first["batch_id"])
    category = await auth_client.post(
        "/categories", json={"name": auto_test_name()}
    )
    assert category.status_code in (200, 201), category.text
    pending = await _payment(auth_client, account_id)
    filed = await auth_client.patch(
        f"/transactions/{pending['id']}",
        json={
            "category_id": category.json()["id"],
            "note": NOTE,
            "spread": {"months": 12},
        },
    )
    assert filed.status_code == 200, filed.text

    # 2. When a later statement brings it in its final state.
    draft = await _upload(auth_client, account_id, statement)

    # 3. Then the Draft counts it so, and the chain closes: the payment has
    # the place this file gives it, not the one it had in the first.
    assert draft["counters"]["updated"] == 1
    assert draft["counters"]["saved"] == 1
    assert draft["counters"]["duplicates"] == 1
    assert Decimal(draft["balance"]["booked"]) == worth
    assert Decimal(draft["balance"]["available"]) == worth
    assert Decimal(draft["balance"]["booked_difference"]) == 0
    assert draft["balance"]["divergence"] is None

    # 4. And lists it among its rows, the newest first, told apart from the
    # new one.
    rows_url = f"/uploads/{draft['batch_id']}/transactions"
    rows = (await auth_client.get(rows_url)).json()
    assert [
        (r["row_number"], r["bank_state"], r["was_pending"]) for r in rows
    ] == listed

    # 5. But nothing is history before it is confirmed.
    assert await _balance(auth_client, account_id) == (
        Decimal("100.00"),
        Decimal("80.00"),
    )
    assert await _payment(auth_client, account_id) == filed.json()

    # 6. Confirmed, it is the same Transaction with all the owner said of it,
    # and the Batch tells the same of it.
    await _confirm(auth_client, draft["batch_id"])
    assert await _balance(auth_client, account_id) == (worth, worth)
    payment = await _payment(auth_client, account_id)
    assert payment["id"] == pending["id"]
    [(_, state, _)] = [row for row in listed if row[2]]
    assert payment["bank_state"] == state
    assert payment["category_id"] == category.json()["id"]
    assert payment["note"] == NOTE
    assert payment["spread"] == filed.json()["spread"] is not None
    assert (await auth_client.get(rows_url)).json() == rows

    # 7. And an older file uploaded late changes nothing of it.
    late = await _upload(auth_client, account_id, PENDING)
    assert late["counters"]["updated"] == 0
    assert late["counters"]["duplicates"] == 2
    await _confirm(auth_client, late["batch_id"])
    assert await _balance(auth_client, account_id) == (worth, worth)
    assert await _payment(auth_client, account_id) == payment


async def test_a_discarded_draft_leaves_a_pending_payment_as_it_was(
    auth_client: AsyncClient, account_factory
):
    """What a Draft would change goes with it, and the statement can bring it
    again."""
    # Given a pending payment, and a Draft that would settle it.
    account_id = (await account_factory())["id"]
    first = await _upload(auth_client, account_id, PENDING)
    await _confirm(auth_client, first["batch_id"])
    before = await _payment(auth_client, account_id)
    draft = await _upload(auth_client, account_id, SETTLED)

    # When the Draft is discarded.
    discarded = await auth_client.delete(f"/uploads/{draft['batch_id']}")

    # Then only its new row went, and the payment is untouched...
    assert discarded.status_code == 200, discarded.text
    assert discarded.json()["transactions_removed"] == 1
    assert await _payment(auth_client, account_id) == before

    # ...until the statement is uploaded again.
    again = await _upload(auth_client, account_id, SETTLED)
    assert again["counters"]["updated"] == 1


@pytest.mark.parametrize(
    ("final", "booked", "available"),
    [
        pytest.param(
            {"completed": BOOKED_AT, "state": "COMPLETED", "balance": "80.00"},
            Decimal("80.00"),
            Decimal("80.00"),
            id="booked",
        ),
        pytest.param(
            {"completed": "", "state": "REVERTED", "balance": ""},
            Decimal("100.00"),
            Decimal("100.00"),
            id="cancelled",
        ),
        pytest.param(
            {"completed": "", "state": "PENDING", "balance": ""},
            Decimal("100.00"),
            Decimal("80.00"),
            id="still_pending",
        ),
    ],
)
async def test_a_payment_renamed_by_the_bank_is_still_the_same_one(
    auth_client: AsyncClient,
    account_factory,
    final: dict[str, str],
    booked: Decimal,
    available: Decimal,
):
    """Regression: a card terminal's own label gave way to the shop's name
    once the payment was booked. Taken for another payment, it was counted
    twice, and the Available Balance stayed short of its amount for good."""
    # 1. Given a confirmed statement with a pending payment, with a Note.
    account_id = (await account_factory())["id"]
    first = await _upload(auth_client, account_id, PENDING)
    await _confirm(auth_client, first["batch_id"])
    pending = await _payment(auth_client, account_id)
    noted = await auth_client.patch(
        f"/transactions/{pending['id']}", json={"note": NOTE}
    )
    assert noted.status_code == 200, noted.text

    # 2. When a later one has it under another name, and is uploaded twice.
    renamed = to_csv_bytes(
        ACCOUNT_HEADER,
        [TOPUP, account_row(**{**PAID, "description": "Renamed"}, **final)],
    )
    for _ in range(2):
        draft = await _upload(auth_client, account_id, renamed)
        assert draft["counters"]["saved"] == 0
        assert Decimal(draft["balance"]["available"]) == available
        await _confirm(auth_client, draft["batch_id"])
        # Still told after confirming: the Transaction has only the new name.
        rows = await auth_client.get(
            f"/uploads/{draft['batch_id']}/transactions"
        )
        assert [r["pending_merchant"] for r in rows.json()] == [SHOP] * draft[
            "counters"
        ]["updated"]

    # 3. And the first file once more: its name for the payment is the old one.
    late = await _upload(auth_client, account_id, PENDING)
    assert late["counters"]["duplicates"] == 2
    await _confirm(auth_client, late["batch_id"])

    # 4. Then it is one payment, with its Note, counted once.
    listed = await auth_client.get(f"/transactions?account_id={account_id}")
    [payment] = [t for t in listed.json() if t["amount"] == pending["amount"]]
    assert (payment["id"], payment["note"]) == (pending["id"], NOTE)
    assert await _balance(auth_client, account_id) == (booked, available)


def _paid(name: str, **state: str) -> dict[str, str]:
    """A payment of the same amount in the same second, under this name."""
    return account_row(**{**PAID, "description": name}, **state)


SETTLED_STATE = {"completed": BOOKED_AT, "state": "COMPLETED"}
PENDING_STATE = {"completed": "", "state": "PENDING", "balance": ""}


async def test_payments_the_bank_tells_apart_stay_two(
    auth_client: AsyncClient, account_factory
):
    """The same amount in the same second is one payment under two names only
    where one of the two is still pending: a statement that lists both, or a
    settled one beside another settled one, means two."""
    # 1. Given a pending payment and a settled one, both confirmed.
    account_id = (await account_factory())["id"]
    pending = _paid(SHOP, **PENDING_STATE)
    one = _paid("One", **SETTLED_STATE, balance="80.00")
    first = await _upload(
        auth_client,
        account_id,
        to_csv_bytes(ACCOUNT_HEADER, [TOPUP, pending, one]),
    )
    assert first["counters"]["saved"] == 3
    await _confirm(auth_client, first["batch_id"])

    # 2. When a later statement has the pending one and a third in that
    # second, but begins after the settled one.
    two = _paid("Two", **SETTLED_STATE, balance="60.00")
    later = await _upload(
        auth_client, account_id, to_csv_bytes(ACCOUNT_HEADER, [pending, two])
    )

    # 3. Then the third is a payment of its own.
    assert later["counters"]["duplicates"] == 1
    assert later["counters"]["saved"] == 1


async def test_each_of_several_renamed_payments_is_found(
    auth_client: AsyncClient, account_factory
):
    """Two tickets bought in one second are two payments, also once the bank
    calls them by the name of a third that was booked before them."""
    # 1. Given two pending payments that look the same, and a booked one.
    account_id = (await account_factory())["id"]
    pending = _paid(SHOP, **PENDING_STATE)
    booked = [
        _paid("Renamed", **SETTLED_STATE, balance=balance)
        for balance in ("80.00", "60.00", "40.00")
    ]
    first = await _upload(
        auth_client,
        account_id,
        to_csv_bytes(ACCOUNT_HEADER, [TOPUP, booked[0], pending, pending]),
    )
    await _confirm(auth_client, first["batch_id"])

    # 2. When a later statement has all three under one name.
    later = await _upload(
        auth_client, account_id, to_csv_bytes(ACCOUNT_HEADER, [TOPUP, *booked])
    )
    await _confirm(auth_client, later["batch_id"])

    # 3. Then each of the two was found, and none is counted twice.
    assert later["counters"]["updated"] == 2
    assert later["counters"]["saved"] == 0
    assert await _balance(auth_client, account_id) == (
        Decimal("40.00"),
        Decimal("40.00"),
    )
