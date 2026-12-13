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
    OWN_ACCOUNT_NAMES,
    SAVING_CASES,
    SAVING_HEADER,
    TARGET_CURRENCY,
    TARGET_PRODUCT,
    UNKNOWN_HEADER,
    RevolutCase,
)


def _account(institution_acc_name: str) -> Account:
    """A real, unsaved Account. Needs no database, so a stub would only be a
    second thing to keep in step with the model."""
    return Account(
        institution_acc_name=institution_acc_name,
        product=TARGET_PRODUCT,
        currency=TARGET_CURRENCY,
    )


def _accounts() -> list[Account]:
    return [_account(name) for name in OWN_ACCOUNT_NAMES]


def _parser() -> RevolutParser:
    accounts = _accounts()
    return RevolutParser(accounts[0], accounts)


def _parse_one(case: RevolutCase, header: list[str]):
    parser = _parser()
    parser.prepare(header)
    return parser.parse([CsvRow(number=1, line=2, data=case.row)])


def _assert_case(case: RevolutCase, header: list[str]) -> None:
    outcome = _parse_one(case, header)

    if case.outcome == "parsed":
        assert not outcome.failed, outcome.failed
        assert not outcome.skipped, outcome.skipped
        assert len(outcome.parsed) == 1
        transaction = outcome.parsed[0].transaction

        if case.transaction_type is not None:
            assert transaction.transaction_type == case.transaction_type
        if case.amount is not None:
            assert transaction.amount == case.amount
        if case.fee is not None:
            assert transaction.fee == case.fee
        if case.merchant is not None:
            assert transaction.merchant == case.merchant
        if case.start_date is not None:
            assert transaction.start_date == case.start_date
        if case.completed_date is not None:
            assert transaction.completed_date == case.completed_date
        if case.bank_state is not None:
            assert transaction.bank_state == case.bank_state
        # Asserted even when None: "the bank gave no figure for this row" is
        # the behaviour, and a stray balance on a pending row would be a
        # reference that does not exist.
        assert transaction.reported_balance == case.reported_balance
        # The raw row is always kept for debugging.
        assert transaction.raw_data == case.row

    elif case.outcome == "skipped":
        assert not outcome.failed, outcome.failed
        assert not outcome.parsed
        # A row of another Product is counted apart from the other skips;
        # the reason code says which pile it is in, and which pile is right.
        skips = outcome.skipped + outcome.foreign_product
        assert len(skips) == 1
        assert skips[0].code == case.code
        expected_pile = (
            outcome.foreign_product
            if case.code is SkipReason.FOREIGN_PRODUCT
            else outcome.skipped
        )
        assert expected_pile == skips

    else:
        assert not outcome.parsed
        assert len(outcome.failed) == 1
        issue = outcome.failed[0]
        assert issue.code == case.code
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
                CsvRow(number=1, line=2, data=ACCOUNT_CASES[1].row),
                CsvRow(number=2, line=3, data=case.row),
            ]
        )

    error = excinfo.value
    assert error.code == case.code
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
        def check_to_skip_tr(self, row, typed):
            return row.data["NoSuchColumn"]  # deliberate KeyError

    accounts = _accounts()
    parser = BuggyParser(accounts[0], accounts)
    parser.prepare(ACCOUNT_HEADER)
    good_row = ACCOUNT_CASES[1].row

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
