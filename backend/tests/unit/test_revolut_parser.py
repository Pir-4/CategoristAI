"""Revolut row behaviour. No database, no mocks — a statement turns into
unsaved model objects, which needs neither.

Every case goes through `read_statement`, the seam an upload reads a file
through, as a one-row file: whether a transfer is internal is decided there,
after the row is parsed, so the parser alone cannot answer a case."""

import pytest

from app.core import Institution, SkipReason
from app.core.exceptions import AppError, UnknownCsvFormatError
from app.models import Account
from app.services.institution_parser import CsvRow, parse_rows
from app.services.institution_parser.revolut import RevolutAccountFormat
from app.services.statement_reader import Statement, read_statement
from tests.test_data.revolut_cases import (
    ACCOUNT_CASES,
    ACCOUNT_HEADER,
    FOREIGN_CURRENCY_CASE,
    OTHER_ACCOUNTS,
    SAVING_CASES,
    SAVING_HEADER,
    TARGET_CURRENCY,
    TARGET_PRODUCT,
    UNKNOWN_HEADER,
    UNKNOWN_ROWS,
    UPLOAD_ACCOUNT,
    VAULT_PRODUCT,
    Failed,
    Parsed,
    RevolutCase,
    Skipped,
    TrackedAccount,
    account_row,
    to_csv_bytes,
)


def _account(tracked: TrackedAccount, product: str = TARGET_PRODUCT) -> Account:
    """A real, unsaved Account. Needs no database, so a stub would only be a
    second thing to keep in step with the model."""
    return Account(
        institution=Institution.REVOLUT,
        aliases=list(tracked.aliases),
        product=product,
        currency=TARGET_CURRENCY,
    )


def _read(
    header: list[str],
    rows: list[dict[str, str]],
    other_accounts: tuple[TrackedAccount, ...] = OTHER_ACCOUNTS,
    product: str = TARGET_PRODUCT,
) -> Statement:
    """Read rows as one statement into the upload account, given all of the
    user's Accounts - the upload account among them, as the upload flow
    passes them."""
    account = _account(UPLOAD_ACCOUNT, product)
    others = [_account(tracked) for tracked in other_accounts]
    return read_statement(
        to_csv_bytes(header, rows), account, [account, *others]
    )


def _assert_case(case: RevolutCase, header: list[str], product: str) -> None:
    outcome = _read(header, [case.row], case.other_accounts, product)

    match case.expect:
        case Parsed() as expected:
            assert not outcome.failed, outcome.failed
            assert not outcome.skipped, outcome.skipped
            assert len(outcome.parsed) == 1
            transaction = outcome.parsed[0].transaction
            actual = {
                name: getattr(transaction, name)
                for name in expected.checked_fields()
            }
            assert actual == expected.checked_fields()
            # The raw row is always kept for debugging.
            assert transaction.raw_data == case.row

        case Skipped(reason=reason):
            assert not outcome.failed, outcome.failed
            assert not outcome.parsed
            # A row of another Product is counted apart from the other skips;
            # the reason code says which pile it is in, and which pile is
            # right.
            pile = (
                outcome.foreign_product
                if reason is SkipReason.FOREIGN_PRODUCT
                else outcome.skipped
            )
            assert [skip.code for skip in pile] == [reason]
            assert len(outcome.skipped) + len(outcome.foreign_product) == 1

        case Failed(code=code):
            assert not outcome.parsed
            assert [issue.code for issue in outcome.failed] == [code]
            issue = outcome.failed[0]
            # The user must be able to find the row in their file.
            assert issue.row_number == 1
            assert issue.line_number == 2


@pytest.mark.parametrize(
    "case", ACCOUNT_CASES, ids=[case.id for case in ACCOUNT_CASES]
)
def test_account_row(case: RevolutCase):
    _assert_case(case, ACCOUNT_HEADER, TARGET_PRODUCT)


@pytest.mark.parametrize(
    "case", SAVING_CASES, ids=[case.id for case in SAVING_CASES]
)
def test_saving_row(case: RevolutCase):
    _assert_case(case, SAVING_HEADER, VAULT_PRODUCT)


def test_an_account_export_is_read_into_a_vault_too():
    """Its Product column holds every Product, so a vault takes its own rows
    from it: only the vault's own layout is tied to one Product."""
    rows = [account_row(product=VAULT_PRODUCT), account_row()]

    statement = _read(ACCOUNT_HEADER, rows, product=VAULT_PRODUCT)

    assert [item.row.number for item in statement.parsed] == [1]
    assert [issue.row_number for issue in statement.foreign_product] == [2]


def test_foreign_currency_rejects_whole_file():
    """One row in another currency means the file belongs to another account.

    File level, not row level: importing the rest would chain two currencies
    together, and the account holds exactly one.
    """
    case = FOREIGN_CURRENCY_CASE

    with pytest.raises(AppError) as excinfo:
        _read(ACCOUNT_HEADER, [account_row(), case.row])

    error = excinfo.value
    assert isinstance(case.expect, Failed)
    assert error.code == case.expect.code
    # The user must be able to find the offending row in their file.
    assert error.context["row_number"] == 2
    assert error.context["line_number"] == 3


def test_unknown_header_rejects_whole_file():
    """An unrecognised file fails once, not once per row."""
    with pytest.raises(UnknownCsvFormatError) as excinfo:
        _read(UNKNOWN_HEADER, UNKNOWN_ROWS)

    assert excinfo.value.context["headers"] == UNKNOWN_HEADER


def test_a_format_bug_becomes_internal_error_without_aborting():
    """A crash inside a format must be reported as an internal error for
    that row, keep its traceback, and leave the other rows importable."""

    class BuggyFormat(RevolutAccountFormat):
        def skip_reason(self, row):
            return row.data["NoSuchColumn"]  # deliberate KeyError

    good_row = account_row()

    outcome = parse_rows(
        BuggyFormat(_account(UPLOAD_ACCOUNT)),
        [
            CsvRow(number=1, line=2, data=good_row),
            CsvRow(number=2, line=3, data=good_row),
        ],
    )

    assert len(outcome.failed) == 2
    assert outcome.has_internal_errors
    # The client gets a generic message; the detail lives in the logs.
    assert "NoSuchColumn" not in outcome.failed[0].message
    assert [issue.row_number for issue in outcome.failed] == [1, 2]
