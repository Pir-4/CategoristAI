"""The weekly cycle end to end: upload, review, correct, confirm, read back.

Wiring only. Every balance rule is a case on the calculator seam in
`tests/unit/test_balance_calculator.py`; what is checked here is that the
real app, over real HTTP, against the real database, puts a draft outside the
confirmed balance until it is confirmed - and that the figures a user sees
come out of that same calculator.

Everything written is rolled back with the surrounding transaction.
"""

from datetime import date
from decimal import Decimal

import pytest
from httpx import AsyncClient

from app.core import ErrorCode, TransactionType
from tests.helpers import auto_test_name
from tests.test_data.golden import golden_file
from tests.test_data.ledger import (
    SEED_CURRENCY,
    SEED_PRODUCT,
)
from tests.test_data.revolut_cases import (
    ACCOUNT_HEADER,
    account_row,
    to_csv_bytes,
)
from tests.test_data.statement_cases import TIED_BOOKING

pytestmark = pytest.mark.asyncio(loop_scope="session")

ZERO = "0.00"

# The golden scenarios these flows upload; their figures come from the same
# expected.toml the unit test checks the files against.
WEEK = golden_file("weekly_statement", "statement.csv")
STATEMENT_IMPORTED_ROWS = WEEK.reading.parsed
STATEMENT_FOREIGN_ROWS = WEEK.reading.foreign_product
STATEMENT_BOOKED = WEEK.reading.booked
STATEMENT_AVAILABLE = WEEK.reading.available
STATEMENT_BOOKED_THROUGH = WEEK.reading.booked_through
# The pending card payment's day: the figures are computed to it, though the
# bank has booked nothing on it. Not in expected.toml - only the API's
# computed_through reports it.
STATEMENT_LAST_DAY = date(2026, 2, 4)

CORRUPTED = golden_file("corrupted_chain", "statement.csv")


def _upload_file(content: bytes, name: str = "statement.csv"):
    return {"upload_file": (name, content, "text/csv")}


def _statement() -> bytes:
    return WEEK.content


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


async def test_the_weekly_cycle_records_what_the_owner_corrected(
    auth_client: AsyncClient, account_factory
):
    """Upload, review, correct, confirm, read back - in that order, on one
    Account, because each step on its own proves nothing about the next.

    The point is the seam between them: a correction made in the Draft has to
    be what the Reconciliation records, not the figures the upload started
    with. A draft exists at all so that the owner can look, fix and only then
    say "this is what the account is worth".
    """
    account = await account_factory()

    # 1. Upload. The draft reports what the account *would* be worth, and
    # agrees with the bank: the reverted row is in neither figure, the
    # pending one only in the available figure, and the foreign-product row
    # is counted on its own and not imported.
    body = await _upload(auth_client, account["id"])
    assert body["batch_status"] == "draft"
    assert body["counters"]["saved"] == STATEMENT_IMPORTED_ROWS
    assert body["counters"]["foreign_product"] == STATEMENT_FOREIGN_ROWS
    assert body["counters"]["skipped"] == 0
    assert Decimal(body["balance"]["booked"]) == STATEMENT_BOOKED
    assert Decimal(body["balance"]["available"]) == STATEMENT_AVAILABLE
    assert Decimal(body["balance"]["reported_booked"]) == STATEMENT_BOOKED
    assert Decimal(body["balance"]["booked_difference"]) == 0
    assert body["balance"]["divergence"] is None

    # 2. Review: none of it counts yet.
    before = await _balance(auth_client, account["id"])
    assert Decimal(before["booked"]) == 0
    assert Decimal(before["available"]) == 0
    assert before["reconciled_through"] is None

    # 3. Correct a row. It has to be the *money*: an edit that cannot move
    # the balance could never be what makes the figures agree.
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

    # 4. The figures move on the next read - and the bank, which never saw
    # the correction, now disagrees at exactly the row that was edited.
    reread = await auth_client.get(f"/uploads/{body['batch_id']}")
    assert reread.status_code == 200, reread.text
    assert reread.json()["status"] == "draft"
    draft = reread.json()["balance"]
    assert Decimal(draft["booked"]) == STATEMENT_BOOKED + moved
    assert Decimal(draft["available"]) == STATEMENT_AVAILABLE + moved
    assert Decimal(draft["reported_booked"]) == STATEMENT_BOOKED
    assert Decimal(draft["booked_difference"]) == moved
    assert draft["divergence"]["transaction_id"] == row["id"]

    # 5. Confirm with the figure from the banking app. It disagrees with the
    # corrected draft, and the confirmation succeeds anyway: blocking it
    # would strand the account on a discrepancy the owner cannot explain,
    # with disabling the check as the only way out. The difference is kept
    # as evidence instead.
    confirmed = await auth_client.post(
        f"/uploads/{body['batch_id']}/confirm",
        json={"available_balance": str(STATEMENT_AVAILABLE)},
    )
    assert confirmed.status_code == 200, confirmed.text
    record = confirmed.json()

    # What the ticket exists for: the record carries the figures *after* the
    # correction. All four are kept, so a later disagreement says which side
    # was wrong.
    assert Decimal(record["computed_booked"]) == STATEMENT_BOOKED + moved
    assert Decimal(record["reported_booked"]) == STATEMENT_BOOKED
    assert Decimal(record["booked_difference"]) == moved
    assert Decimal(record["computed_available"]) == STATEMENT_AVAILABLE + moved
    assert Decimal(record["reported_available"]) == STATEMENT_AVAILABLE
    assert Decimal(record["available_difference"]) == moved
    # Reconciled to the last *booked* day, not to the pending row's day: the
    # bank printed no balance beside a pending payment, so nothing about it
    # has been checked. Nor is it the day it was confirmed.
    assert record["reconciled_through"].startswith(
        str(STATEMENT_BOOKED_THROUGH)
    )

    # The rows are history now, corrected figures and all...
    after = await _balance(auth_client, account["id"])
    assert Decimal(after["booked"]) == STATEMENT_BOOKED + moved
    assert Decimal(after["available"]) == STATEMENT_AVAILABLE + moved
    assert after["reconciled_through"] == str(STATEMENT_BOOKED_THROUGH)
    # ...while the figures themselves are current to the pending row.
    assert after["computed_through"] == str(STATEMENT_LAST_DAY)
    assert after["currency"] == account["currency"]

    # 6. Read it back from the history: the same record, unchanged.
    history = await auth_client.get(
        f"/accounts/{account['id']}/reconciliations"
    )
    assert history.status_code == 200, history.text
    assert history.json() == [record]


@pytest.mark.parametrize(
    "figure",
    [
        # Eleven digits before the point; the record holds ten. This was a
        # 500 from the database.
        pytest.param("99999999999.00", id="too_large"),
        # The record was rounded, and no longer said what was entered.
        pytest.param("986.254", id="fraction_of_a_penny"),
    ],
)
async def test_a_figure_the_record_cannot_hold_does_not_confirm(
    auth_client: AsyncClient, account_factory, figure: str
):
    """A slip in the figure from the banking app is refused, and the Draft
    is still there to confirm with the right one."""
    # Given an account with a draft open.
    account = await account_factory()
    draft = await _upload(auth_client, account["id"])

    # When it is confirmed with such a figure.
    refused = await auth_client.post(
        f"/uploads/{draft['batch_id']}/confirm",
        json={"available_balance": figure},
    )

    # Then it is refused, and the draft is still a draft.
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == ErrorCode.REQUEST_VALIDATION_FAILED
    reread = await auth_client.get(f"/uploads/{draft['batch_id']}")
    assert reread.json()["status"] == "draft"


async def test_a_second_upload_is_refused_while_a_draft_is_open(
    auth_client: AsyncClient, account_factory
):
    """Otherwise "the balance after this import" stops being one number."""
    # Given an account with a draft open.
    account = await account_factory()
    first = await _upload(auth_client, account["id"])

    # When a second statement is uploaded to it.
    second = await auth_client.post(
        f"/uploads?account_id={account['id']}",
        files=_upload_file(_statement()),
    )

    # Then it is refused, naming the draft in the way.
    assert second.status_code == 409, second.text
    body = second.json()
    assert body["code"] == ErrorCode.DRAFT_ALREADY_OPEN
    # The owner has to be able to go and deal with the draft in the way.
    assert body["details"]["batch_id"] == first["batch_id"]


async def test_discarding_a_draft_leaves_no_rows_behind(
    auth_client: AsyncClient, account_factory
):
    """A bad file leaves no trace, and the account is uploadable again."""
    # Given an account with a draft open.
    account = await account_factory()
    first = await _upload(auth_client, account["id"])

    # When the draft is discarded.
    discarded = await auth_client.delete(f"/uploads/{first['batch_id']}")

    # Then its rows are gone from the account...
    assert discarded.status_code == 200, discarded.text
    assert discarded.json()["transactions_removed"] == STATEMENT_IMPORTED_ROWS

    listed = await auth_client.get("/transactions")
    assert listed.status_code == 200, listed.text
    assert not [t for t in listed.json() if t["account_id"] == account["id"]]

    # And nothing is in the way any more.
    again = await _upload(auth_client, account["id"])
    assert again["counters"]["saved"] == STATEMENT_IMPORTED_ROWS


@pytest.mark.parametrize("action", ["confirm", "discard"])
async def test_a_confirmed_statement_is_not_decided_about_again(
    auth_client: AsyncClient, account_factory, action: str
):
    """A page left open on a Draft confirmed elsewhere must neither rewrite
    its Reconciliation nor throw away what is history by now."""
    # Given a statement confirmed already.
    account = await account_factory()
    draft = await _upload(auth_client, account["id"])
    path = f"/uploads/{draft['batch_id']}"
    figure = {"available_balance": str(STATEMENT_AVAILABLE)}
    confirmed = await auth_client.post(f"{path}/confirm", json=figure)
    assert confirmed.status_code == 200, confirmed.text

    # When it is confirmed again, or discarded.
    refused = await (
        auth_client.post(f"{path}/confirm", json={"available_balance": ZERO})
        if action == "confirm"
        else auth_client.delete(path)
    )

    # Then it is refused, and the account is worth what it was.
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == ErrorCode.BATCH_ALREADY_CONFIRMED
    balance = await _balance(auth_client, account["id"])
    assert Decimal(balance["available"]) == STATEMENT_AVAILABLE


async def test_an_opening_balance_anchors_the_account_and_shows_in_history(
    auth_client: AsyncClient, account_factory
):
    """An account adopted mid-life starts from what it already held - here
    a debt, which an overdrawn account is adopted with."""
    # Given an account created with an opening balance below zero.
    account = await account_factory(
        opening_balance="-250.00", opening_balance_date="2026-01-01"
    )

    # When its balance and its history are read.
    balance = await _balance(auth_client, account["id"])
    # Then the balance starts from that amount...
    assert Decimal(balance["booked"]) == Decimal("-250.00")

    # And the history shows it as one Opening Balance row.
    listed = await auth_client.get("/transactions")
    assert listed.status_code == 200, listed.text
    opening = [t for t in listed.json() if t["account_id"] == account["id"]]
    # Visible in the history like any other transaction, and of a type that
    # statistics can exclude without inspecting merchants or amounts.
    assert len(opening) == 1
    assert opening[0]["transaction_type"] == TransactionType.OPENING_BALANCE
    assert Decimal(opening[0]["amount"]) == Decimal("-250.00")


async def test_an_opening_amount_without_its_date_is_refused(
    auth_client: AsyncClient, account_factory
):
    """Half an anchor anchors nothing, and defaulting the other half would
    invent an opening balance the owner never stated."""
    # When an account is created with an opening amount but no date.
    body = await account_factory(opening_balance="250.00", expect_status=422)

    # Then the account is refused as incomplete.
    assert body["code"] == ErrorCode.OPENING_BALANCE_INCOMPLETE


async def test_the_list_gives_every_account_its_own_confirmed_balance(
    auth_client: AsyncClient, account_factory, register_user
):
    """What the owner has, account by account: a Draft is not theirs yet, a
    closed account still holds what it held, and no two are added up."""
    # Given a confirmed statement with a pending payment in it...
    confirmed = await account_factory()
    draft = await _upload(auth_client, confirmed["id"])
    answer = await auth_client.post(
        f"/uploads/{draft['batch_id']}/confirm",
        json={"available_balance": ZERO},
    )
    assert answer.status_code == 200, answer.text
    # ...the same statement only drafted, over an opening balance...
    drafted = await account_factory(
        opening_balance="40.00", opening_balance_date="2026-01-01"
    )
    await _upload(auth_client, drafted["id"])
    # ...a closed account in another currency, and another user's.
    closed = await account_factory(
        currency="EUR",
        opening_balance="-7.00",
        opening_balance_date="2026-01-01",
    )
    answer = await auth_client.patch(
        f"/accounts/{closed['id']}", json={"is_active": False}
    )
    assert answer.status_code == 200, answer.text
    other = await register_user()
    theirs = await auth_client.post(
        "/accounts",
        json={
            "name": auto_test_name(6),
            "institution": "revolut",
            "currency": str(SEED_CURRENCY),
            "product": SEED_PRODUCT,
        },
        headers=other.headers,
    )
    assert theirs.status_code == 200, theirs.text

    # When the balances are listed.
    listed = await auth_client.get("/accounts/balances")

    # Then each of mine has its own figures, and nothing else is there.
    assert listed.status_code == 200, listed.text
    figures = {
        each["account_id"]: (
            each["currency"],
            Decimal(each["booked"]),
            Decimal(each["available"]),
        )
        for each in listed.json()
    }
    assert figures == {
        confirmed["id"]: ("GBP", STATEMENT_BOOKED, STATEMENT_AVAILABLE),
        drafted["id"]: ("GBP", Decimal("40.00"), Decimal("40.00")),
        closed["id"]: ("EUR", Decimal("-7.00"), Decimal("-7.00")),
    }


REVERTED_ROW = account_row(
    description="Streaming Service", amount="-5.00", state="REVERTED"
)
SAVINGS_ROW = account_row(product="Savings", amount="-5.00")


@pytest.mark.parametrize(
    ("opening", "row", "confirm", "has_history"),
    [
        pytest.param(None, None, False, False, id="nothing_at_all"),
        pytest.param(None, REVERTED_ROW, False, False, id="a_draft_only"),
        pytest.param(ZERO, None, False, True, id="an_opening_balance_of_zero"),
        # The owner compared zero with their app and confirmed it: that is a
        # Balance, whatever became of the rows.
        pytest.param(None, REVERTED_ROW, True, True, id="reverted_rows_only"),
        pytest.param(None, SAVINGS_ROW, True, True, id="no_rows_added"),
    ],
)
async def test_a_balance_not_known_yet_is_told_apart_from_zero(
    auth_client: AsyncClient,
    account_factory,
    opening: str | None,
    row: dict | None,
    confirm: bool,
    has_history: bool,
):
    """All of these add up to zero, and only some of them mean it: the rest
    are accounts still to be uploaded to."""
    # Given an account whose confirmed rows add up to nothing.
    stated = (
        {}
        if opening is None
        else {"opening_balance": opening, "opening_balance_date": "2026-01-01"}
    )
    account = await account_factory(**stated)
    if row is not None:
        draft = await auth_client.post(
            f"/uploads?account_id={account['id']}",
            files=_upload_file(to_csv_bytes(ACCOUNT_HEADER, [row])),
        )
        assert draft.status_code == 200, draft.text
        if confirm:
            confirmed = await auth_client.post(
                f"/uploads/{draft.json()['batch_id']}/confirm",
                json={"available_balance": ZERO},
            )
            assert confirmed.status_code == 200, confirmed.text

    # When the balances are listed.
    listed = await auth_client.get("/accounts/balances")

    # Then the figure is zero, and says whether it is one.
    assert listed.status_code == 200, listed.text
    [balance] = listed.json()
    assert Decimal(balance["available"]) == 0
    assert balance["has_history"] is has_history


async def test_a_total_across_currencies_is_refused_not_converted(
    auth_client: AsyncClient, account_factory
):
    """Never show a number that adds pounds to euros."""
    # Given a pound account and a euro account.
    pounds = await account_factory(currency="GBP")
    euros = await account_factory(currency="EUR")

    # When their balances are asked for together.
    together = await auth_client.get(
        "/balances",
        params=[("account_id", pounds["id"]), ("account_id", euros["id"])],
    )

    # Then the total is refused, not converted.
    assert together.status_code == 422, together.text
    assert together.json()["code"] == ErrorCode.BALANCE_CURRENCY_MISMATCH

    # And two accounts in one currency do add up.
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
    # Given an account holding 40.00.
    account = await account_factory(
        opening_balance="40.00", opening_balance_date="2026-01-01"
    )

    # When its id is named twice in one total.
    total = await auth_client.get(
        "/balances",
        params=[("account_id", account["id"]), ("account_id", account["id"])],
    )

    # Then it is counted once.
    assert total.status_code == 200, total.text
    assert Decimal(total.json()["booked"]) == Decimal("40.00")
    assert len(total.json()["accounts"]) == 1


async def test_a_corrupted_chain_names_the_row_it_broke_at(
    auth_client: AsyncClient, account_factory
):
    """The payoff of keeping the bank's figure beside every row.

    "Off by 5.00" sends the owner through two thousand rows; "row 3 of your
    file" sends them to the cause - also after a reload, and only while it is
    a row of the file they are looking at.
    """
    # 1. Given a statement whose Balance column breaks at row 3.
    account = await account_factory()
    expected = CORRUPTED.reading.divergence
    assert expected is not None

    # 2. When it is uploaded.
    response = await auth_client.post(
        f"/uploads?account_id={account['id']}",
        files=_upload_file(CORRUPTED.content),
    )

    # 3. Then the draft names that row and the gap.
    assert response.status_code == 200, response.text
    balance = response.json()["balance"]
    divergence = balance["divergence"]

    assert divergence is not None
    assert divergence["row_number"] == expected.row
    assert Decimal(divergence["difference"]) == expected.difference
    # The statement row itself, so the owner can see what they are looking at.
    assert divergence["row"]["Description"] == "Coffee Shop"
    # The import is not refused: the owner fixes the rows and confirms.
    assert response.json()["counters"]["saved"] == STATEMENT_IMPORTED_ROWS

    # 4. And reading the draft again says exactly the same.
    batch_id = response.json()["batch_id"]
    reread = await auth_client.get(f"/uploads/{batch_id}")
    assert reread.status_code == 200, reread.text
    assert reread.json()["balance"] == balance

    # 5. Once it is history, the next file's draft still names the row, but
    # not by a number: that would point into the wrong file.
    confirmed = await auth_client.post(
        f"/uploads/{batch_id}/confirm",
        json={"available_balance": balance["available"]},
    )
    assert confirmed.status_code == 200, confirmed.text
    later = await _upload(auth_client, account["id"])
    found = later["balance"]["divergence"]
    assert found["transaction_id"] == divergence["transaction_id"]
    assert found["row_number"] is None


async def test_a_draft_names_the_days_its_own_rows_cover(
    auth_client: AsyncClient, account_factory
):
    """The period is how the owner notices a file that belongs elsewhere, so
    it is the file's: neither the account's earlier history nor the foreign
    product's row a day before widens it."""
    # Given an account whose history starts before the statement.
    account = await account_factory(
        opening_balance="40.00", opening_balance_date="2026-01-01"
    )

    # When the statement is uploaded.
    first = await _upload(auth_client, account["id"])

    # Then the draft covers its first row to its last, a reverted one.
    draft = await auth_client.get(f"/uploads/{first['batch_id']}")
    assert draft.status_code == 200, draft.text
    assert draft.json()["period"] == {
        "first_day": "2026-02-02",
        "last_day": "2026-02-05",
    }

    # And the same file again, all of it known by now, covers no day at all.
    confirmed = await auth_client.post(
        f"/uploads/{first['batch_id']}/confirm",
        json={"available_balance": ZERO},
    )
    assert confirmed.status_code == 200, confirmed.text
    again = await _upload(auth_client, account["id"])
    empty = await auth_client.get(f"/uploads/{again['batch_id']}")
    assert empty.status_code == 200, empty.text
    assert empty.json()["period"] is None


async def test_rows_booked_at_the_same_moment_keep_the_banks_order(
    auth_client: AsyncClient, account_factory
):
    """Regression: a tie in booking time was broken by start date.

    That swapped two rows the bank had written the other way round, and the
    divergence report sent the owner to a row with nothing wrong with it.
    The bank's order is the file's order, so that is what breaks the tie.
    """
    # Given a statement with two rows booked in the same second.
    account = await account_factory()
    csv_bytes = TIED_BOOKING.content

    # When it is uploaded.
    response = await auth_client.post(
        f"/uploads?account_id={account['id']}", files=_upload_file(csv_bytes)
    )

    # Then the chain closes: the bank's order was kept.
    assert response.status_code == 200, response.text
    balance = response.json()["balance"]
    assert balance["divergence"] is None
    assert Decimal(balance["booked_difference"]) == 0


async def test_editing_a_confirmed_row_does_not_rewrite_past_reconciliations(
    auth_client: AsyncClient, account_factory
):
    """A Reconciliation is evidence of what the owner saw at the time.

    It is not a cache of a calculation, so a later correction to an old
    transaction must leave it exactly as it was - even though the account's
    balance moves.
    """
    # Given a confirmed upload and its Reconciliation.
    account = await account_factory()
    body = await _upload(auth_client, account["id"])
    confirmed = await auth_client.post(
        f"/uploads/{body['batch_id']}/confirm",
        json={"available_balance": str(STATEMENT_AVAILABLE)},
    )
    assert confirmed.status_code == 200, confirmed.text
    recorded = confirmed.json()

    # When one of its rows is edited afterwards.
    row = next(
        t for t in body["transactions"] if t["merchant"] == "Coffee Shop"
    )
    edited = await auth_client.patch(
        f"/transactions/{row['id']}", json={"amount": "-999.00"}
    )
    assert edited.status_code == 200, edited.text

    # Then the balance moves...
    moved = await _balance(auth_client, account["id"])
    assert Decimal(moved["booked"]) != STATEMENT_BOOKED

    # And the record of what was agreed with the bank does not.
    history = await auth_client.get(
        f"/accounts/{account['id']}/reconciliations"
    )
    assert history.status_code == 200, history.text
    assert history.json() == [recorded]


async def test_an_accounts_history_is_what_its_balance_counts_newest_first(
    client: AsyncClient, register_user
):
    """The owner opens an Account to see what is behind its Balance: the
    confirmed rows by Purchase Day, the last made first, whenever the bank
    booked them, and not a Draft's. A reverted row is there and counts for
    nothing.
    """
    # 1. Given an Account with an Opening Balance, a confirmed statement, and
    #    an older one still a Draft.
    owner = await register_user()
    client.headers.update(owner.headers)
    created = await client.post(
        "/accounts",
        json={
            "name": auto_test_name(6),
            "institution": "revolut",
            "currency": str(SEED_CURRENCY),
            "product": SEED_PRODUCT,
            "opening_balance": "100.00",
            "opening_balance_date": "2026-01-01",
        },
    )
    assert created.status_code == 200, created.text
    account_id = created.json()["id"]

    async def upload(content: bytes) -> dict:
        uploaded = await client.post(
            f"/uploads?account_id={account_id}", files=_upload_file(content)
        )
        assert uploaded.status_code == 200, uploaded.text
        return uploaded.json()

    async def confirm(draft: dict) -> None:
        confirmed = await client.post(
            f"/uploads/{draft['batch_id']}/confirm",
            json={"available_balance": draft["balance"]["available"]},
        )
        assert confirmed.status_code == 200, confirmed.text

    async def history() -> list[dict]:
        listed = await client.get(f"/accounts/{account_id}/transactions")
        assert listed.status_code == 200, listed.text
        return listed.json()

    await confirm(await upload(TIED_BOOKING.content))
    draft = await upload(WEEK.content)

    # 2. When its history is read, then the Draft is not in it, and the row
    #    made first and booked last ("Bakery") comes after the other three.
    march = ["Corner Shop", "Book Store", "ACME PAYROLL LTD", "Bakery"]
    assert [t["merchant"] for t in await history()] == [
        *march,
        "Opening balance",
    ]

    # 3. When the Draft is confirmed, its rows take their place by date.
    await confirm(draft)
    rows = await history()
    assert [(t["merchant"], t["bank_state"]) for t in rows] == [
        *((merchant, "settled") for merchant in march),
        ("Streaming Service", "reverted"),
        ("Transit Operator", "pending"),
        ("Coffee Shop", "settled"),
        ("ACME PAYROLL LTD", "settled"),
        ("Opening balance", "settled"),
    ]

    # 4. And they add up to the Balance.
    counted = [t for t in rows if t["bank_state"] != "reverted"]
    balance = await _balance(client, account_id)
    assert Decimal(balance["available"]) == sum(
        Decimal(t["amount"]) - Decimal(t["fee"]) for t in counted
    )

    # 5. And what of it is left to file is listed in the same order.
    left = await client.get(
        "/transactions",
        params={"status": "uncategorized", "account_id": account_id},
    )
    assert left.status_code == 200, left.text
    assert [t["merchant"] for t in left.json()] == [
        *march,
        "Transit Operator",
        "Coffee Shop",
        "ACME PAYROLL LTD",
    ]

    # 6. And another User's Account reads as missing.
    stranger = await register_user()
    client.headers.update(stranger.headers)
    foreign = await client.get(f"/accounts/{account_id}/transactions")
    assert foreign.status_code == 404, foreign.text
    assert foreign.json()["code"] == ErrorCode.ACCOUNT_NOT_FOUND


async def test_payments_made_at_the_same_moment_keep_the_banks_order(
    auth_client: AsyncClient, account_factory
):
    """The Purchase Day alone does not order an Account's history: rows can
    share it, every row of a day where the bank gives no time does. Those stay
    in the order the bank booked them, the last booked first.
    """
    # Given three payments made at one moment, booked in an order that is
    # neither the file's nor the alphabet's, forwards or backwards: the
    # database returns rows in either when nothing sorts them.
    account = await account_factory()
    made = "2026-04-01 09:00:00"
    statement = to_csv_bytes(
        ACCOUNT_HEADER,
        [
            account_row(
                started=made,
                completed=f"2026-04-{day} 06:00:00",
                description=merchant,
                amount="-10.00",
                balance=balance,
            )
            for merchant, day, balance in (
                ("Bakery", "03", "-20.00"),
                ("Grocer", "02", "-10.00"),
                ("Florist", "04", "-30.00"),
            )
        ],
    )
    uploaded = await auth_client.post(
        f"/uploads?account_id={account['id']}", files=_upload_file(statement)
    )
    assert uploaded.status_code == 200, uploaded.text
    confirmed = await auth_client.post(
        f"/uploads/{uploaded.json()['batch_id']}/confirm",
        json={"available_balance": "-30.00"},
    )
    assert confirmed.status_code == 200, confirmed.text

    # When the Account's history is read.
    listed = await auth_client.get(f"/accounts/{account['id']}/transactions")

    # Then the last booked comes first.
    assert listed.status_code == 200, listed.text
    assert [t["merchant"] for t in listed.json()] == [
        "Florist",
        "Bakery",
        "Grocer",
    ]


async def test_two_savings_vaults_are_distinct_accounts(
    auth_client: AsyncClient, account_factory
):
    """An Account is one Product, so the bank's two vaults are two Accounts
    that the system can tell apart - and each carries its own balance."""
    # Given two vaults with the same name and product.
    first = await account_factory(name="auto_test_vault", product="Savings")
    second = await account_factory(name="auto_test_vault", product="Savings")

    # When accounts are listed.
    listed = await auth_client.get("/accounts")
    assert listed.status_code == 200, listed.text
    mine = {a["id"]: a for a in listed.json()}

    # Then they are two distinct Savings accounts.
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
        # An alias is matched as a substring of descriptions, so a blank one
        # would be found in every transfer and make them all internal, and
        # one of a letter or two in most of them. Counted once stripped.
        (
            "short_alias",
            {"aliases": [" ab "]},
            ErrorCode.REQUEST_VALIDATION_FAILED,
        ),
        # The name is free text, but it has to be one: spaces are stripped.
        (
            "blank_name",
            {"name": "   "},
            ErrorCode.REQUEST_VALIDATION_FAILED,
        ),
        # Eleven digits before the point; the stored amount holds ten. This
        # was a 500 from the database.
        (
            "opening_balance_too_large",
            {
                "opening_balance": "99999999999.00",
                "opening_balance_date": "2026-01-01",
            },
            ErrorCode.REQUEST_VALIDATION_FAILED,
        ),
    ],
)
async def test_a_bad_account_field_is_refused(
    auth_client: AsyncClient, label: str, payload: dict, code: ErrorCode
):
    """A typo must be refused at account creation, not discovered later as an
    import that silently took nothing in."""
    # Given an account payload with one bad field.
    # When it is sent.
    body = await auth_client.post(
        "/accounts",
        json={
            "name": auto_test_name(6),
            "institution": "revolut",
            "currency": str(SEED_CURRENCY),
            "product": SEED_PRODUCT,
            **payload,
        },
    )

    # Then it is refused with that field's code.
    assert body.status_code == 422, f"{label}: {body.text}"
    assert body.json()["code"] == code
