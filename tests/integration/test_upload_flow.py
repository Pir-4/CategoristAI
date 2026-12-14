"""End-to-end upload: real HTTP, real database, real parser.

An upload lands as a Draft, so "upload the same file again" now means
"confirm, then upload again": while a draft is open a second upload to the
same account is refused by design, and that refusal has its own test in
`test_balance_flow.py`.

Everything written here is rolled back with the surrounding transaction.
"""

import pytest
from httpx import AsyncClient

from app.core import SkipReason
from tests.test_data.golden import golden_file
from tests.test_data.revolut_cases import (
    ACCOUNT_CASES,
    ACCOUNT_HEADER,
    UNKNOWN_HEADER,
    UNKNOWN_ROWS,
    cases_to_csv,
    counts,
    to_csv_bytes,
)
from tests.test_data.statement_cases import REPEATED_SAVING

pytestmark = pytest.mark.asyncio(loop_scope="session")

# A GBP row, then a EUR one: the file belongs to another Account.
FOREIGN_CURRENCY = golden_file("foreign_currency", "statement.csv")
FOREIGN_CURRENCY_ROW = 2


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
    account = await account_factory(institution_acc_name="GBP General")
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


async def test_identical_rows_are_all_kept_and_stay_idempotent(
    auth_client: AsyncClient, account_factory
):
    """A statement may legitimately repeat the same row. All copies must be
    imported, and re-uploading must still add nothing."""
    # 1. Upload a statement that repeats one row: every copy is saved.
    account = await account_factory()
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


async def test_upload_rejects_a_statement_in_another_currency(
    auth_client: AsyncClient, account_factory
):
    """File level, not row level: an account holds exactly one currency, so
    a surviving foreign row means this file belongs somewhere else."""
    # Given a GBP account and a statement with a EUR row in it.
    account = await account_factory()
    csv_bytes = FOREIGN_CURRENCY.content

    # When the statement is uploaded.
    response = await auth_client.post(
        f"/uploads?account_id={account['id']}", files=_upload_file(csv_bytes)
    )

    # Then the whole file is refused, naming the EUR row.
    assert response.status_code == 422, response.text
    body = response.json()
    assert body["code"] == FOREIGN_CURRENCY.error
    # The user must be told which row to look at.
    assert body["details"]["row_number"] == FOREIGN_CURRENCY_ROW
    assert "Traceback" not in body["message"]


async def test_upload_rejects_unknown_account(auth_client: AsyncClient):
    """An upload to an account that does not exist is a coded 404."""
    # Given an account id that matches nothing.
    missing = "00000000-0000-0000-0000-000000000000"

    # When a statement is uploaded to it.
    response = await auth_client.post(
        f"/uploads?account_id={missing}",
        files=_upload_file(cases_to_csv(ACCOUNT_CASES, ACCOUNT_HEADER)),
    )

    # Then the account is not found.
    assert response.status_code == 404
    assert response.json()["code"] == "account_not_found"


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "", None),
        ("POST", "/confirm", {"available_balance": "0.00"}),
        ("DELETE", "", None),
    ],
    ids=["read", "confirm", "discard"],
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
