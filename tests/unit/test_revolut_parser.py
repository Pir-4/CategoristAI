"""Revolut parser behaviour. No database, no mocks — the parser turns rows
into unsaved model objects, which needs neither."""

import pytest

from app.core import SkipReason
from app.core.exceptions import AppError, UnknownCsvFormatError
from app.models import Account
from app.services.institution_parser.revolut import RevolutParser
from app.services.institution_parser.rows import CsvRow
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
    UPLOAD_ACCOUNT,
    Failed,
    Parsed,
    RevolutCase,
    Skipped,
    TrackedAccount,
    account_row,
)


def _account(tracked: TrackedAccount) -> Account:
    """A real, unsaved Account. Needs no database, so a stub would only be a
    second thing to keep in step with the model."""
    return Account(
        institution_acc_name=tracked.institution_acc_name,
        aliases=list(tracked.aliases),
        product=TARGET_PRODUCT,
        currency=TARGET_CURRENCY,
    )


def _parser(
    other_accounts: tuple[TrackedAccount, ...] = OTHER_ACCOUNTS,
) -> RevolutParser:
    """A parser for the upload account, given all of the user's Accounts -
    the upload account among them, as the upload flow passes them."""
    account = _account(UPLOAD_ACCOUNT)
    others = [_account(tracked) for tracked in other_accounts]
    return RevolutParser(account, [account, *others])


def _parse_one(case: RevolutCase, header: list[str]):
    parser = _parser(case.other_accounts)
    parser.prepare(header)
    return parser.parse([CsvRow(number=1, line=2, data=case.row)])


def _assert_case(case: RevolutCase, header: list[str]) -> None:
    outcome = _parse_one(case, header)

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
    _assert_case(case, ACCOUNT_HEADER)


@pytest.mark.parametrize(
    "case", SAVING_CASES, ids=[case.id for case in SAVING_CASES]
)
def test_saving_row(case: RevolutCase):
    _assert_case(case, SAVING_HEADER)


def test_foreign_currency_rejects_whole_file():
    """One row in another currency means the file belongs to another account.

    File level, not row level: importing the rest would chain two currencies
    together, and the account holds exactly one.
    """
    case = FOREIGN_CURRENCY_CASE
    parser = _parser()
    parser.prepare(ACCOUNT_HEADER)

    with pytest.raises(AppError) as excinfo:
        parser.parse(
            [
                CsvRow(number=1, line=2, data=account_row()),
                CsvRow(number=2, line=3, data=case.row),
            ]
        )

    error = excinfo.value
    assert isinstance(case.expect, Failed)
    assert error.code == case.expect.code
    # The user must be able to find the offending row in their file.
    assert error.context["row_number"] == 2
    assert error.context["line_number"] == 3


def test_unknown_header_rejects_whole_file():
    """An unrecognised file fails once, not once per row."""
    parser = _parser()

    with pytest.raises(UnknownCsvFormatError) as excinfo:
        parser.prepare(UNKNOWN_HEADER)

    assert excinfo.value.context["headers"] == UNKNOWN_HEADER


def test_parser_bug_becomes_internal_error_without_aborting():
    """A crash inside the parser must be reported as an internal error for
    that row, keep its traceback, and leave the other rows importable."""

    class BuggyParser(RevolutParser):
        def check_to_skip_tr(self, row):
            return row.data["NoSuchColumn"]  # deliberate KeyError

    account = _account(UPLOAD_ACCOUNT)
    parser = BuggyParser(account, [account])
    parser.prepare(ACCOUNT_HEADER)
    good_row = account_row()

    outcome = parser.parse(
        [
            CsvRow(number=1, line=2, data=good_row),
            CsvRow(number=2, line=3, data=good_row),
        ]
    )

    assert len(outcome.failed) == 2
    assert outcome.has_internal_errors
    # The client gets a generic message; the detail lives in the logs.
    assert "NoSuchColumn" not in outcome.failed[0].message
    assert [issue.row_number for issue in outcome.failed] == [1, 2]
