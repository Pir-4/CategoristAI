"""End-to-end upload: real HTTP, real database, real parser.

An upload lands as a Draft, so "upload the same file again" now means
"confirm, then upload again": while a draft is open a second upload to the
same account is refused by design, and that refusal has its own test in
`test_balance_flow.py`.

Everything written here is rolled back with the surrounding transaction.
"""

from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import BatchStatus, ErrorCode, SkipReason, settings
from tests.test_data.golden import GoldenFile, golden_file
from tests.test_data.revolut_cases import (
    ACCOUNT_CASES,
    ACCOUNT_HEADER,
    UNKNOWN_HEADER,
    UNKNOWN_ROWS,
    account_row,
    cases_to_csv,
    counts,
    to_csv_bytes,
)
from tests.test_data.statement_cases import REPEATED_SAVING, TIED_BOOKING

pytestmark = pytest.mark.asyncio(loop_scope="session")

# A GBP row, then a EUR one: the file belongs to another Account.
FOREIGN_CURRENCY = golden_file("foreign_currency", "statement.csv")
FOREIGN_CURRENCY_ROW = 2

# A vault's own export, sent to a Current Account.
VAULT_EXPORT = golden_file("vault_export_into_current", "statement.csv")

# What both the upload's response and the Batch say about the file's rows.
REPORT_FIELDS = {
    "counters",
    "has_internal_errors",
    "issues_truncated",
    "duplicates",
    "skipped",
    "failed",
}


def _upload_file(content: bytes, name: str = "statement.csv"):
    return {"upload_file": (name, content, "text/csv")}


async def _confirm(auth_client: AsyncClient, batch_id: str) -> None:
    """Make a draft into history so the account can take another file."""
    response = await auth_client.post(
        f"/uploads/{batch_id}/confirm", json={"available_balance": "0.00"}
    )
    assert response.status_code == 200, response.text


async def test_upload_reports_saved_skipped_and_duplicates(
    auth_client: AsyncClient, account_factory
):
    """The row-case table, uploaded as one file, is counted the way the
    table says; every issue is locatable; and the same file uploaded again
    imports nothing.
    """
    # 1. Upload every row case of the table as one statement.
    account = await account_factory()
    csv_bytes = cases_to_csv(ACCOUNT_CASES, ACCOUNT_HEADER)
    expected = counts(ACCOUNT_CASES)

    response = await auth_client.post(
        f"/uploads?account_id={account['id']}", files=_upload_file(csv_bytes)
    )

    # 2. Every row is counted where the table says it belongs.
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["counters"] == {
        "total_rows": len(ACCOUNT_CASES),
        "parsed": expected["parsed"],
        "saved": expected["parsed"],
        "updated": 0,
        "duplicates": 0,
        "skipped": expected["skipped"],
        "foreign_product": expected["foreign_product"],
        "failed": expected["failed"],
    }
    assert body["has_internal_errors"] is False
    assert body["issues_truncated"] is False

    # 3. Every issue points at a locatable row.
    for issue in body["skipped"] + body["failed"]:
        assert issue["row_number"] is not None
        assert issue["line_number"] == issue["row_number"] + 1  # header offset

    # The row of another product is counted, never silently dropped - the
    # owner's real export carries 87 of them - but on a counter of its own,
    # not as a skip: `skipped` is left for this account's own rows.
    assert SkipReason.FOREIGN_PRODUCT not in [
        issue["code"] for issue in body["skipped"]
    ]

    # The response id is the same id the logs are tagged with.
    assert response.headers["X-Request-ID"] == body["upload_id"]

    # 4. Confirm, then upload the same file again: nothing new comes in.
    await _confirm(auth_client, body["batch_id"])
    again = await auth_client.post(
        f"/uploads?account_id={account['id']}", files=_upload_file(csv_bytes)
    )

    assert again.status_code == 200, again.text
    repeat = again.json()["counters"]
    assert repeat["saved"] == 0
    assert repeat["duplicates"] == expected["parsed"]


async def test_a_batch_read_again_reports_what_its_upload_did(
    auth_client: AsyncClient, account_factory, monkeypatch
):
    """A failed row is not in the Draft, so the report is the only thing that
    tells of it. Kept in the upload's response alone, the warning was gone
    after a reload; the same report must come back, cut lists included, also
    once the Batch is history."""
    # 1. Given room for one row in each list, and more failed rows than that.
    monkeypatch.setattr(settings.upload, "max_issues_in_response", 1)
    account = await account_factory()
    expected = counts(ACCOUNT_CASES)
    assert expected["failed"] > 1

    # 2. When the statement is uploaded.
    response = await auth_client.post(
        f"/uploads?account_id={account['id']}",
        files=_upload_file(cases_to_csv(ACCOUNT_CASES, ACCOUNT_HEADER)),
    )
    assert response.status_code == 200, response.text
    uploaded = response.json()

    # 3. Then the list is cut and says so, while the counter stays exact.
    assert len(uploaded["failed"]) == 1
    assert uploaded["issues_truncated"] is True
    assert uploaded["counters"]["failed"] == expected["failed"]

    # 4. And the Batch read again reports the same, field by field.
    draft = await auth_client.get(f"/uploads/{uploaded['batch_id']}")
    assert draft.status_code == 200, draft.text
    report = draft.json()["report"]
    assert report == {field: uploaded[field] for field in REPORT_FIELDS}

    # 5. Confirming it changes nothing about what became of the file.
    await _confirm(auth_client, uploaded["batch_id"])
    confirmed = await auth_client.get(f"/uploads/{uploaded['batch_id']}")
    assert confirmed.json()["report"] == report


async def test_a_batch_lists_its_own_rows_the_newest_first(
    auth_client: AsyncClient, account_factory
):
    """The owner reads the Draft as they read their banking app: its rows, not
    the Account's history, the last booked first, two booked in the same
    second included. Each keeps its row number, to be found in the file."""
    # 1. Given an Account with an earlier upload in its history.
    account = await account_factory()
    earlier = await auth_client.post(
        f"/uploads?account_id={account['id']}",
        files=_upload_file(cases_to_csv(ACCOUNT_CASES, ACCOUNT_HEADER)),
    )
    assert earlier.status_code == 200, earlier.text
    await _confirm(auth_client, earlier.json()["batch_id"])

    # 2. And a Draft whose first row was booked last, with that row edited.
    response = await auth_client.post(
        f"/uploads?account_id={account['id']}",
        files=_upload_file(TIED_BOOKING.content),
    )
    assert response.status_code == 200, response.text
    draft = response.json()
    edited = await auth_client.patch(
        f"/transactions/{draft['transactions'][0]['id']}",
        json={"merchant": "Corrected"},
    )
    assert edited.status_code == 200, edited.text

    # 3. When its rows are read.
    rows = await auth_client.get(f"/uploads/{draft['batch_id']}/transactions")

    # 4. Then they are the file's, from the last booked to the first.
    assert rows.status_code == 200, rows.text
    assert [(row["row_number"], row["merchant"]) for row in rows.json()] == [
        (1, "Corrected"),
        (4, "Book Store"),
        (3, "Corner Shop"),
        (2, "ACME PAYROLL LTD"),
    ]


async def test_a_batch_lists_the_transactions_its_file_repeats(
    auth_client: AsyncClient, account_factory, register_user
):
    """The owner checks that what the app calls already known really is the
    same payment: so it is shown as they left it, and found by its row in the
    file that repeats it, not in the one that first brought it."""

    def row(day: str, shop: str) -> dict[str, str]:
        at = f"2026-02-{day} 10:00:00"
        return account_row(
            started=at, completed=at, description=shop, amount="-1.00"
        )

    first, second, third, fourth = (
        row("01", "First"),
        row("02", "Second"),
        row("03", "Third"),
        row("04", "Fourth"),
    )
    # 1. Given a confirmed statement, with a Note on one of its rows since.
    account_id = (await account_factory())["id"]
    url = f"/uploads?account_id={account_id}"
    earlier = await auth_client.post(
        url,
        files=_upload_file(
            to_csv_bytes(ACCOUNT_HEADER, [first, second, third])
        ),
    )
    assert earlier.status_code == 200, earlier.text
    await _confirm(auth_client, earlier.json()["batch_id"])
    ids = {t["merchant"]: t["id"] for t in earlier.json()["transactions"]}
    noted = await auth_client.patch(
        f"/transactions/{ids['Third']}", json={"note": "Lunch"}
    )
    assert noted.status_code == 200, noted.text

    # 2. When the next one repeats two of them and brings a new one.
    draft = await auth_client.post(
        url,
        files=_upload_file(
            to_csv_bytes(ACCOUNT_HEADER, [second, third, fourth])
        ),
    )
    assert draft.status_code == 200, draft.text
    known_url = f"/uploads/{draft.json()['batch_id']}/known-transactions"
    known = await auth_client.get(known_url)

    # 3. Then those two are listed, the newest first, and not the new one.
    assert known.status_code == 200, known.text
    assert [(t["id"], t["note"], t["row_number"]) for t in known.json()] == [
        (ids["Third"], "Lunch", 2),
        (ids["Second"], None, 1),
    ]

    # 4. To their owner only.
    stranger = await register_user()
    refused = await auth_client.get(known_url, headers=stranger.headers)
    assert refused.status_code == 404
    assert refused.json()["code"] == ErrorCode.BATCH_NOT_FOUND


async def test_a_batch_from_before_reports_were_kept_still_reads(
    client: AsyncClient,
    session: AsyncSession,
    register_user,
    transaction_factory,
):
    """Such a Batch has no report, and its rows may have no position either:
    it says so instead of failing, and lists the last started first."""
    # Given an old Batch whose later row was stored first.
    owner = await register_user()
    later = await transaction_factory(
        owner.user_id, batch_status=BatchStatus.CONFIRMED
    )
    sooner = await transaction_factory(
        owner.user_id,
        account_id=later.account_id,
        start_date=later.start_date - timedelta(days=1),
    )
    sooner.batch_id = later.batch_id
    await session.flush()

    # When it is read.
    url = f"/uploads/{later.batch_id}"
    batch = await client.get(url, headers=owner.headers)
    rows = await client.get(f"{url}/transactions", headers=owner.headers)
    known = await client.get(f"{url}/known-transactions", headers=owner.headers)

    # Then it has no report, and its rows are in order, without a number.
    assert batch.status_code == 200, batch.text
    assert batch.json()["report"] is None
    assert rows.status_code == 200, rows.text
    assert [(row["id"], row["row_number"]) for row in rows.json()] == [
        (str(later.id), None),
        (str(sooner.id), None),
    ]
    assert known.status_code == 200, known.text
    assert known.json() == []


async def test_identical_rows_are_all_kept_and_stay_idempotent(
    auth_client: AsyncClient, account_factory
):
    """A statement may legitimately repeat the same row. All copies must be
    imported, and re-uploading must still add nothing."""
    # 1. Upload a statement that repeats one row: every copy is saved.
    account = await account_factory(product=REPEATED_SAVING.account.product)
    csv_bytes = REPEATED_SAVING.content
    rows = REPEATED_SAVING.reading.parsed

    first = await auth_client.post(
        f"/uploads?account_id={account['id']}", files=_upload_file(csv_bytes)
    )

    assert first.status_code == 200, first.text
    assert first.json()["counters"]["saved"] == rows

    # 2. Confirm, then upload it again: every copy is a duplicate.
    await _confirm(auth_client, first.json()["batch_id"])
    second = await auth_client.post(
        f"/uploads?account_id={account['id']}", files=_upload_file(csv_bytes)
    )

    assert second.status_code == 200, second.text
    counters = second.json()["counters"]
    assert counters["saved"] == 0
    assert counters["duplicates"] == rows


async def test_upload_rejects_unknown_format(
    auth_client: AsyncClient, account_factory
):
    """A file in no known format is a coded 422 naming the headers it saw,
    not a stacktrace."""
    # Given a file whose header no parser knows.
    account = await account_factory()
    csv_bytes = to_csv_bytes(UNKNOWN_HEADER, UNKNOWN_ROWS)

    # When it is uploaded.
    response = await auth_client.post(
        f"/uploads?account_id={account['id']}", files=_upload_file(csv_bytes)
    )

    # Then it is refused as an unknown format, with its headers.
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "csv_format_unknown"
    assert body["request_id"]
    assert body["details"]["headers"] == UNKNOWN_HEADER
    # A clean message, not a stacktrace.
    assert "Traceback" not in body["message"]


@pytest.mark.parametrize(
    ("statement", "details"),
    [
        # The user must be told which row to look at.
        (FOREIGN_CURRENCY, {"row_number": FOREIGN_CURRENCY_ROW}),
        # ...or, where no row is to blame, which Product the file is for.
        (
            VAULT_EXPORT,
            {"statement_products": ["Savings"], "account_product": "Current"},
        ),
    ],
    ids=["another_currency", "another_product"],
)
async def test_a_statement_of_another_account_is_refused_whole(
    auth_client: AsyncClient,
    account_factory,
    statement: GoldenFile,
    details: dict,
):
    """File level, not row level: an account holds exactly one currency and
    one Product, so this file belongs somewhere else. Nothing of it stays: a
    Draft left behind would block the right file."""
    # Given a GBP Current account.
    account = await account_factory()

    # When a statement that belongs to another account is uploaded.
    response = await auth_client.post(
        f"/uploads?account_id={account['id']}",
        files=_upload_file(statement.content),
    )

    # Then the whole file is refused, saying why.
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == statement.error
    assert body["details"].items() >= details.items()
    assert "Traceback" not in body["message"]

    # And no Draft is in the way of the right statement.
    right = await auth_client.post(
        f"/uploads?account_id={account['id']}",
        files=_upload_file(cases_to_csv(ACCOUNT_CASES, ACCOUNT_HEADER)),
    )
    assert right.status_code == 200, right.text


async def test_an_upload_to_an_account_that_is_not_yours_is_not_found(
    auth_client: AsyncClient, account_factory, register_user
):
    """Another owner's account answers exactly like a missing one, also
    while it has a Draft open: the refusal for that would name the Draft."""
    # Given an account of mine with a draft open, and another user.
    account = await account_factory()
    statement = cases_to_csv(ACCOUNT_CASES, ACCOUNT_HEADER)
    draft = await auth_client.post(
        f"/uploads?account_id={account['id']}", files=_upload_file(statement)
    )
    assert draft.status_code == 200, draft.text
    other = await register_user()

    # When they upload to it, and to an id that matches nothing.
    for account_id in (account["id"], "00000000-0000-0000-0000-000000000000"):
        response = await auth_client.post(
            f"/uploads?account_id={account_id}",
            files=_upload_file(statement),
            headers=other.headers,
        )

        # Then neither account is found.
        assert response.status_code == 404, response.text
        assert response.json()["code"] == "account_not_found"


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "", None),
        ("GET", "/transactions", None),
        ("POST", "/confirm", {"available_balance": "0.00"}),
        ("DELETE", "", None),
    ],
    ids=["read", "read_rows", "confirm", "discard"],
)
async def test_a_batch_that_is_not_yours_is_not_found(
    auth_client: AsyncClient,
    account_factory,
    register_user,
    method: str,
    path: str,
    body: dict | None,
):
    """The authorisation hole: one owner reading, confirming or discarding
    another owner's Draft by its id.

    Answered as a missing batch, not as a forbidden one, so a batch id
    cannot be probed to learn that it exists.
    """
    # Given a Draft uploaded by one owner.
    account = await account_factory()
    uploaded = await auth_client.post(
        f"/uploads?account_id={account['id']}",
        files=_upload_file(cases_to_csv(ACCOUNT_CASES, ACCOUNT_HEADER)),
    )
    assert uploaded.status_code == 200, uploaded.text
    batch_id = uploaded.json()["batch_id"]

    # When another owner acts on it by its id.
    other = await register_user()
    response = await auth_client.request(
        method, f"/uploads/{batch_id}{path}", json=body, headers=other.headers
    )

    # Then the batch is not found, and it is still the first owner's Draft.
    assert response.status_code == 404, response.text
    assert response.json()["code"] == "batch_not_found"
    still_there = await auth_client.get(f"/uploads/{batch_id}")
    assert still_there.json()["status"] == "draft"
