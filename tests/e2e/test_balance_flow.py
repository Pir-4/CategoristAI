"""The weekly cycle end to end: upload, review, correct, confirm, read back.

Wiring only. Every balance rule is a case on the calculator seam in
`tests/unit/test_balance_calculator.py`; what is checked here is that the
real app, over real HTTP, against the real database, puts a draft outside the
confirmed balance until it is confirmed - and that the figures a user sees
come out of that same calculator.

Everything written is rolled back with the surrounding transaction.
"""

from decimal import Decimal

import pytest
from httpx import AsyncClient

from app.core import ErrorCode, TransactionType
from tests.helpers import auto_test_name
from tests.test_data.ledger import (
    SEED_CURRENCY,
    SEED_INSTITUTION_ACC_NAME,
    SEED_PRODUCT,
)
from tests.test_data.revolut_cases import (
    ACCOUNT_HEADER,
    STATEMENT_AVAILABLE,
    STATEMENT_BOOKED,
    STATEMENT_FOREIGN_ROWS,
    STATEMENT_IMPORTED_ROWS,
    STATEMENT_BOOKED_THROUGH,
    STATEMENT_LAST_DAY,
    STATEMENT_ROWS,
    DIVERGING_DIFFERENCE,
    DIVERGING_ROW_NUMBER,
    diverging_statement,
    to_csv_bytes,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

ZERO = "0.00"


def _upload_file(content: bytes, name: str = "statement.csv"):
    return {"upload_file": (name, content, "text/csv")}


def _statement() -> bytes:
    return to_csv_bytes(ACCOUNT_HEADER, STATEMENT_ROWS)


async def _upload(auth_client: AsyncClient, account_id: str) -> dict:
    response = await auth_client.post(
        f"/uploads?account_id={account_id}", files=_upload_file(_statement())
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _balance(auth_client: AsyncClient, account_id: str, **params) -> dict:
    response = await auth_client.get(
        f"/accounts/{account_id}/balance", params=params
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_a_draft_stays_out_of_the_balance_until_it_is_confirmed(
    auth_client: AsyncClient, account_factory
):
    """The whole weekly ritual, and the reason a draft exists at all.

    An upload's rows exist and are counted in the figure shown for review,
    but the account is not worth them until the owner has looked and said so.
    """
    account = await account_factory()
    body = await _upload(auth_client, account["id"])

    # The draft reports what the account *would* be worth, and agrees with
    # the bank: the reverted row is in neither figure, the pending one only
    # in the available figure, and the foreign-product row is not imported.
    assert body["batch_status"] == "draft"
    assert body["counters"]["saved"] == STATEMENT_IMPORTED_ROWS
    assert body["counters"]["skipped"] == STATEMENT_FOREIGN_ROWS
    assert Decimal(body["balance"]["booked"]) == STATEMENT_BOOKED
    assert Decimal(body["balance"]["available"]) == STATEMENT_AVAILABLE
    assert Decimal(body["balance"]["reported_booked"]) == STATEMENT_BOOKED
    assert Decimal(body["balance"]["booked_difference"]) == 0
    assert body["balance"]["divergence"] is None

    # ...and none of it counts yet.
    before = await _balance(auth_client, account["id"])
    assert Decimal(before["booked"]) == 0
    assert Decimal(before["available"]) == 0
    assert before["reconciled_through"] is None

    confirmed = await auth_client.post(
        f"/uploads/{body['batch_id']}/confirm",
        json={"available_balance": str(STATEMENT_AVAILABLE)},
    )
    assert confirmed.status_code == 200, confirmed.text
    record = confirmed.json()

    # All four figures are kept, so a later disagreement says which side was
    # wrong - and the day it reconciles to is not the day it was confirmed.
    assert Decimal(record["computed_booked"]) == STATEMENT_BOOKED
    assert Decimal(record["reported_booked"]) == STATEMENT_BOOKED
    assert Decimal(record["computed_available"]) == STATEMENT_AVAILABLE
    assert Decimal(record["reported_available"]) == STATEMENT_AVAILABLE
    assert Decimal(record["booked_difference"]) == 0
    assert Decimal(record["available_difference"]) == 0
    # Reconciled to the last *booked* day, not to the pending row's day: the
    # bank printed no balance beside a pending payment, so nothing about it
    # has been checked.
    assert record["reconciled_through"].startswith(
        str(STATEMENT_BOOKED_THROUGH)
    )

    after = await _balance(auth_client, account["id"])
    assert Decimal(after["booked"]) == STATEMENT_BOOKED
    assert Decimal(after["available"]) == STATEMENT_AVAILABLE
    assert after["reconciled_through"] == str(STATEMENT_BOOKED_THROUGH)
    # ...while the figures themselves are current to the pending row.
    assert after["computed_through"] == str(STATEMENT_LAST_DAY)
    assert after["currency"] == account["currency"]

    history = await auth_client.get(
        f"/accounts/{account['id']}/reconciliations"
    )
    assert history.status_code == 200, history.text
    assert [r["id"] for r in history.json()] == [record["id"]]


async def test_a_second_upload_is_refused_while_a_draft_is_open(
    auth_client: AsyncClient, account_factory
):
    """Otherwise "the balance after this import" stops being one number."""
    account = await account_factory()
    first = await _upload(auth_client, account["id"])

    second = await auth_client.post(
        f"/uploads?account_id={account['id']}",
        files=_upload_file(_statement()),
    )

    assert second.status_code == 409, second.text
    body = second.json()
    assert body["code"] == ErrorCode.DRAFT_ALREADY_OPEN
    # The owner has to be able to go and deal with the draft in the way.
    assert body["details"]["batch_id"] == first["batch_id"]


async def test_discarding_a_draft_leaves_no_rows_behind(
    auth_client: AsyncClient, account_factory
):
    """A bad file leaves no trace, and the account is uploadable again."""
    account = await account_factory()
    first = await _upload(auth_client, account["id"])

    discarded = await auth_client.delete(f"/uploads/{first['batch_id']}")

    assert discarded.status_code == 200, discarded.text
    assert discarded.json()["transactions_removed"] == STATEMENT_IMPORTED_ROWS

    listed = await auth_client.get("/transactions")
    assert listed.status_code == 200, listed.text
    assert not [t for t in listed.json() if t["account_id"] == account["id"]]

    # Nothing is in the way any more.
    again = await _upload(auth_client, account["id"])
    assert again["counters"]["saved"] == STATEMENT_IMPORTED_ROWS


async def test_correcting_a_draft_row_moves_the_figures_it_reports(
    auth_client: AsyncClient, account_factory
):
    """Compare, fix, compare again - the reason a draft is editable at all.

    The owner reads a figure that disagrees with their banking app, corrects
    the row the parser got wrong, and the next read shows the new figure. The
    correction has to be to the *money*: an edit that cannot move the balance
    could never make the two agree.
    """
    account = await account_factory()
    body = await _upload(auth_client, account["id"])
    row = next(
        t
        for t in body["transactions"]
        if t["bank_state"] == "settled" and t["merchant"] == "Coffee Shop"
    )
    correction = Decimal("-30.00")
    moved = correction - Decimal(row["amount"])

    edited = await auth_client.patch(
        f"/transactions/{row['id']}",
        json={"merchant": "auto_test_corrected", "amount": str(correction)},
    )
    assert edited.status_code == 200, edited.text

    reread = await auth_client.get(f"/uploads/{body['batch_id']}")
    assert reread.status_code == 200, reread.text
    balance = reread.json()["balance"]
    assert reread.json()["status"] == "draft"
    assert Decimal(balance["booked"]) == STATEMENT_BOOKED + moved
    assert Decimal(balance["available"]) == STATEMENT_AVAILABLE + moved
    # And the bank now disagrees, which is the whole point of the loop: the
    # owner can see the edit took the chain away from the statement.
    assert Decimal(balance["reported_booked"]) == STATEMENT_BOOKED
    assert Decimal(balance["booked_difference"]) == moved


async def test_confirming_with_a_difference_records_it_instead_of_refusing(
    auth_client: AsyncClient, account_factory
):
    """An account is never stranded on a discrepancy the owner cannot explain.

    Blocking this would leave disabling the check as the only way out, so the
    confirmation succeeds and the difference becomes evidence.
    """
    account = await account_factory()
    body = await _upload(auth_client, account["id"])
    claimed = STATEMENT_AVAILABLE + Decimal("3.00")

    confirmed = await auth_client.post(
        f"/uploads/{body['batch_id']}/confirm",
        json={"available_balance": str(claimed)},
    )

    assert confirmed.status_code == 200, confirmed.text
    record = confirmed.json()
    assert Decimal(record["reported_available"]) == claimed
    assert Decimal(record["available_difference"]) == Decimal("-3.00")


async def test_an_opening_balance_anchors_the_account_and_shows_in_history(
    auth_client: AsyncClient, account_factory
):
    """An account adopted mid-life starts from the money it already held."""
    account = await account_factory(
        opening_balance="250.00", opening_balance_date="2026-01-01"
    )

    balance = await _balance(auth_client, account["id"])
    assert Decimal(balance["booked"]) == Decimal("250.00")

    listed = await auth_client.get("/transactions")
    assert listed.status_code == 200, listed.text
    opening = [t for t in listed.json() if t["account_id"] == account["id"]]
    # Visible in the history like any other transaction, and of a type that
    # statistics can exclude without inspecting merchants or amounts.
    assert len(opening) == 1
    assert opening[0]["transaction_type"] == TransactionType.OPENING_BALANCE
    assert Decimal(opening[0]["amount"]) == Decimal("250.00")


async def test_an_opening_amount_without_its_date_is_refused(
    auth_client: AsyncClient, account_factory
):
    """Half an anchor anchors nothing, and defaulting the other half would
    invent an opening balance the owner never stated."""
    body = await account_factory(opening_balance="250.00", expect_status=422)

    assert body["code"] == ErrorCode.OPENING_BALANCE_INCOMPLETE


async def test_a_total_across_currencies_is_refused_not_converted(
    auth_client: AsyncClient, account_factory
):
    """Never show a number that adds pounds to euros."""
    pounds = await account_factory(currency="GBP")
    euros = await account_factory(currency="EUR")

    together = await auth_client.get(
        "/balances",
        params=[("account_id", pounds["id"]), ("account_id", euros["id"])],
    )

    assert together.status_code == 422, together.text
    assert together.json()["code"] == ErrorCode.BALANCE_CURRENCY_MISMATCH

    # Two accounts in one currency do add up.
    also_pounds = await account_factory(
        currency="GBP",
        opening_balance="40.00",
        opening_balance_date="2026-01-01",
    )
    total = await auth_client.get(
        "/balances",
        params=[
            ("account_id", pounds["id"]),
            ("account_id", also_pounds["id"]),
        ],
    )
    assert total.status_code == 200, total.text
    assert total.json()["currency"] == "GBP"
    assert Decimal(total.json()["booked"]) == Decimal("40.00")


async def test_naming_the_same_account_twice_does_not_double_it(
    auth_client: AsyncClient, account_factory
):
    """The one thing this endpoint must never do is show a wrong number, and
    a repeated id is the cheapest way to get one."""
    account = await account_factory(
        opening_balance="40.00", opening_balance_date="2026-01-01"
    )

    total = await auth_client.get(
        "/balances",
        params=[("account_id", account["id"]), ("account_id", account["id"])],
    )

    assert total.status_code == 200, total.text
    assert Decimal(total.json()["booked"]) == Decimal("40.00")
    assert len(total.json()["accounts"]) == 1


async def test_a_corrupted_chain_names_the_row_it_broke_at(
    auth_client: AsyncClient, account_factory
):
    """The payoff of keeping the bank's figure beside every row.

    "Off by 5.00" sends the owner through two thousand rows; "row 3 of your
    file" sends them to the cause.
    """
    account = await account_factory()
    csv_bytes = to_csv_bytes(ACCOUNT_HEADER, diverging_statement())

    response = await auth_client.post(
        f"/uploads?account_id={account['id']}", files=_upload_file(csv_bytes)
    )

    assert response.status_code == 200, response.text
    balance = response.json()["balance"]
    divergence = balance["divergence"]

    assert divergence is not None
    assert divergence["row_number"] == DIVERGING_ROW_NUMBER
    assert divergence["line_number"] == DIVERGING_ROW_NUMBER + 1  # header
    assert Decimal(divergence["difference"]) == DIVERGING_DIFFERENCE
    # The statement row itself, so the owner can see what they are looking at.
    assert divergence["row"]["Description"] == "Coffee Shop"
    # The import is not refused: the owner fixes the rows and confirms.
    assert response.json()["counters"]["saved"] == STATEMENT_IMPORTED_ROWS


async def test_editing_a_confirmed_row_does_not_rewrite_past_reconciliations(
    auth_client: AsyncClient, account_factory
):
    """A Reconciliation is evidence of what the owner saw at the time.

    It is not a cache of a calculation, so a later correction to an old
    transaction must leave it exactly as it was - even though the account's
    balance moves.
    """
    account = await account_factory()
    body = await _upload(auth_client, account["id"])
    confirmed = await auth_client.post(
        f"/uploads/{body['batch_id']}/confirm",
        json={"available_balance": str(STATEMENT_AVAILABLE)},
    )
    assert confirmed.status_code == 200, confirmed.text
    recorded = confirmed.json()

    row = next(
        t for t in body["transactions"] if t["merchant"] == "Coffee Shop"
    )
    edited = await auth_client.patch(
        f"/transactions/{row['id']}", json={"amount": "-999.00"}
    )
    assert edited.status_code == 200, edited.text

    # The balance moves...
    moved = await _balance(auth_client, account["id"])
    assert Decimal(moved["booked"]) != STATEMENT_BOOKED

    # ...and the record of what was agreed with the bank does not.
    history = await auth_client.get(
        f"/accounts/{account['id']}/reconciliations"
    )
    assert history.status_code == 200, history.text
    assert history.json() == [recorded]


async def test_two_savings_vaults_are_distinct_accounts(
    auth_client: AsyncClient, account_factory
):
    """An Account is one Product, so the bank's two vaults are two Accounts
    that the system can tell apart - and each carries its own balance."""
    first = await account_factory(
        institution_acc_name="GBP Savings", product="Savings"
    )
    second = await account_factory(
        institution_acc_name="GBP Savings", product="Savings"
    )

    listed = await auth_client.get("/accounts")
    assert listed.status_code == 200, listed.text
    mine = {a["id"]: a for a in listed.json()}

    assert first["id"] != second["id"]
    assert mine[first["id"]]["product"] == "Savings"
    assert mine[second["id"]]["product"] == "Savings"
    assert mine[first["id"]]["currency"] == str(SEED_CURRENCY)


@pytest.mark.parametrize(
    ("label", "payload", "code"),
    [
        # A currency is ISO 4217 and means the same at every bank, so the
        # type itself refuses an unknown one.
        (
            "unknown_currency",
            {"currency": "XYZ"},
            ErrorCode.REQUEST_VALIDATION_FAILED,
        ),
        # A product is the institution's own word, so what is valid depends
        # on which bank this is - checked against that bank's parser, and
        # refused with a code of its own.
        (
            "unknown_product",
            {"product": "Shoebox"},
            ErrorCode.ACCOUNT_PRODUCT_UNKNOWN,
        ),
        # ...and a product another institution might well have is still not
        # one of this one's.
        (
            "another_banks_product",
            {"product": "Checking"},
            ErrorCode.ACCOUNT_PRODUCT_UNKNOWN,
        ),
    ],
)
async def test_an_unknown_currency_or_product_is_refused(
    auth_client: AsyncClient, label: str, payload: dict, code: ErrorCode
):
    """A typo must be refused at account creation, not discovered later as an
    import that silently took nothing in."""
    body = await auth_client.post(
        "/accounts",
        json={
            "name": auto_test_name(6),
            "institution": "revolut",
            "institution_acc_name": SEED_INSTITUTION_ACC_NAME,
            "currency": str(SEED_CURRENCY),
            "product": SEED_PRODUCT,
            **payload,
        },
    )

    assert body.status_code == 422, f"{label}: {body.text}"
    assert body.json()["code"] == code
