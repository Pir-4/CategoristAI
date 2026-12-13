"""Revolut CSV cases — the single source of truth for the test suite.

Every case is a real shape observed in a genuine Revolut export, with all
identifying values replaced: no real brand, city, employer, person, amount or
date survives. The *structure* is preserved byte for byte (quoting, the pound
sign, thousands separators, blank fields), because that structure is what the
parser actually has to cope with.

Used twice:
  * unit tests parametrize over these lists;
  * the e2e test writes the same rows to a CSV and uploads it.
"""

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from app.core import (
    BankState,
    Currency,
    ErrorCode,
    SkipReason,
    TransactionType,
)

ACCOUNT_HEADER = [
    "Type",
    "Product",
    "Started Date",
    "Completed Date",
    "Description",
    "Amount",
    "Fee",
    "Currency",
    "State",
    "Balance",
]

SAVING_HEADER = ["Date", "Description", "Money out", "Money in", "Balance"]

# Account names the parser is given; a description containing one of these
# makes a Transfer internal rather than external.
OWN_ACCOUNT_NAMES = ["GBP Savings", "GBP General"]

# What the account being uploaded to is. Rows of any other Product are
# dropped; a row in any other Currency aborts the file.
TARGET_PRODUCT = "Current"
TARGET_CURRENCY = Currency.GBP
FOREIGN_PRODUCT = "Savings"

MERCHANT_MAX_LENGTH = 150
_LONG_DESCRIPTION = "Very Long Merchant Name " * 10  # 240 chars


@dataclass(frozen=True)
class RevolutCase:
    """One CSV row plus what the parser must make of it."""

    id: str
    row: dict[str, str]
    outcome: Literal["parsed", "skipped", "failed", "aborted"]
    """`aborted` is a file-level verdict: this row makes the whole upload
    unimportable, so no other row of the same file is considered."""

    transaction_type: TransactionType | None = None
    amount: Decimal | None = None
    fee: Decimal | None = None
    merchant: str | None = None
    start_date: datetime | None = None
    completed_date: datetime | None = None
    bank_state: BankState | None = None
    reported_balance: Decimal | None = None

    code: ErrorCode | SkipReason | None = None


def _account_row(
    type_: str,
    started: str,
    completed: str,
    description: str,
    amount: str,
    state: str = "COMPLETED",
    fee: str = "0.00",
    product: str = TARGET_PRODUCT,
    balance: str = "100.00",
    currency: str = str(TARGET_CURRENCY),
) -> dict[str, str]:
    return {
        "Type": type_,
        "Product": product,
        "Started Date": started,
        "Completed Date": completed,
        "Description": description,
        "Amount": amount,
        "Fee": fee,
        "Currency": currency,
        "State": state,
        "Balance": balance,
    }


def _saving_row(
    date: str, description: str, out: str, in_: str, balance: str
) -> dict[str, str]:
    return {
        "Date": date,
        "Description": description,
        "Money out": out,
        "Money in": in_,
        "Balance": balance,
    }


ACCOUNT_CASES: list[RevolutCase] = [
    RevolutCase(
        # Deliberately FIRST in the file. In the owner's real export the
        # foreign Savings block precedes the Current one, so a parser that
        # guessed the product from the first block would pick the wrong one
        # and import 87 rows of money that is not on this account. The filter
        # reads the account's declared Product, never the file.
        id="foreign_product_block_comes_first_and_is_skipped",
        row=_account_row(
            "Transfer",
            "2025-04-12 10:59:09",
            "2025-04-12 10:59:09",
            "To pocket GBP Savings from GBP",
            "500.00",
            product=FOREIGN_PRODUCT,
            balance="57784.04",
        ),
        outcome="skipped",
        code=SkipReason.FOREIGN_PRODUCT,
    ),
    RevolutCase(
        id="card_payment_is_expense",
        row=_account_row(
            "Card Payment",
            "2025-03-31 19:50:16",
            "2025-04-01 18:08:55",
            "Coffee Shop",
            "-12.50",
        ),
        outcome="parsed",
        transaction_type=TransactionType.EXPENSE,
        amount=Decimal("-12.50"),
        fee=Decimal("0.00"),
        merchant="Coffee Shop",
        completed_date=datetime(2025, 4, 1, 18, 8, 55),
        bank_state=BankState.SETTLED,
        # The bank printed a figure beside it, so it is kept as the reference
        # a later disagreement is traced against.
        reported_balance=Decimal("100.00"),
    ),
    RevolutCase(
        # A pending card payment already moves the balance in the Revolut app,
        # so it must be imported, not skipped.
        id="card_payment_pending_is_kept",
        row=_account_row(
            "Card Payment",
            "2026-08-23 04:15:25",
            "",
            "Transit Operator",
            "-1.75",
            state="PENDING",
            balance="",
        ),
        outcome="parsed",
        transaction_type=TransactionType.EXPENSE,
        amount=Decimal("-1.75"),
        # Completed Date is blank -> falls back to Started Date.
        completed_date=datetime(2026, 8, 23, 4, 15, 25),
        # Pending: the bank has not booked it, so it is in the available
        # figure only and the bank gives no balance to compare against.
        bank_state=BankState.PENDING,
        reported_balance=None,
    ),
    RevolutCase(
        # Defensive, not observed: Revolut leaves Balance blank on every
        # pending row in the real export. The rule is "the booked chain only
        # has a figure for a row the bank has booked", and that must hold
        # because it is the rule, not because the export happens to agree -
        # a stray figure here would be a reference the chain cannot use.
        id="a_balance_printed_on_a_pending_row_is_not_a_reference",
        row=_account_row(
            "Card Payment",
            "2026-08-24 09:10:11",
            "",
            "Transit Operator",
            "-2.20",
            state="PENDING",
            balance="97.80",
        ),
        outcome="parsed",
        transaction_type=TransactionType.EXPENSE,
        bank_state=BankState.PENDING,
        reported_balance=None,
    ),
    RevolutCase(
        # A refund is only real once it completes.
        id="card_refund_pending_is_skipped",
        row=_account_row(
            "Card Refund",
            "2026-08-23 12:14:20",
            "",
            "Pet Store",
            "2.06",
            state="PENDING",
            balance="",
        ),
        outcome="skipped",
        code=SkipReason.PENDING_REFUND,
    ),
    RevolutCase(
        id="reverted_row_falls_back_to_start_date",
        row=_account_row(
            "Card Payment",
            "2025-04-01 10:13:08",
            "",
            "Streaming Service",
            "-1.01",
            state="REVERTED",
            balance="",
        ),
        outcome="parsed",
        transaction_type=TransactionType.EXPENSE,
        completed_date=datetime(2025, 4, 1, 10, 13, 8),
        # Reverted money never moved. The row stays in the history so the
        # owner can see the payment was cancelled; it is in no balance.
        bank_state=BankState.REVERTED,
        reported_balance=None,
    ),
    RevolutCase(
        # amount is 0.00 and the real value sits in Fee, so neither sign check
        # fires: the explicit "Charge" branch is what classifies this row.
        id="charge_with_zero_amount_is_expense",
        row=_account_row(
            "Charge",
            "2025-05-28 01:16:12",
            "2025-05-28 01:16:12",
            "Premium plan fee",
            "0.00",
            fee="7.99",
        ),
        outcome="parsed",
        transaction_type=TransactionType.EXPENSE,
        amount=Decimal("0.00"),
        fee=Decimal("7.99"),
        merchant="Premium plan fee",
        bank_state=BankState.SETTLED,
        reported_balance=Decimal("100.00"),
    ),
    RevolutCase(
        id="transfer_naming_own_account_is_internal",
        row=_account_row(
            "Transfer",
            "2025-04-12 10:59:09",
            "2025-04-12 10:59:09",
            "To pocket GBP Savings from GBP",
            "500.00",
        ),
        outcome="parsed",
        transaction_type=TransactionType.INTERNAL_TRANSFER,
        merchant="pocket GBP Savings from GBP",
        bank_state=BankState.SETTLED,
        reported_balance=Decimal("100.00"),
    ),
    RevolutCase(
        id="transfer_to_person_is_external",
        row=_account_row(
            "Transfer",
            "2025-05-01 17:15:57",
            "2025-05-01 17:15:58",
            "Transfer to Alice Example",
            "-150.00",
        ),
        outcome="parsed",
        transaction_type=TransactionType.EXTERNAL_TRANSFER,
        merchant="Alice Example",
        bank_state=BankState.SETTLED,
        reported_balance=Decimal("100.00"),
    ),
    RevolutCase(
        id="topup_strips_payment_from_prefix",
        row=_account_row(
            "Topup",
            "2025-04-11 13:34:56",
            "2025-04-11 13:34:57",
            "Payment from ACME PAYROLL LTD",
            "2500.00",
        ),
        outcome="parsed",
        transaction_type=TransactionType.INCOME,
        merchant="ACME PAYROLL LTD",
        bank_state=BankState.SETTLED,
        reported_balance=Decimal("100.00"),
    ),
    RevolutCase(
        id="positive_exchange_is_income",
        row=_account_row(
            "Exchange",
            "2025-04-28 15:30:45",
            "2025-04-28 15:30:45",
            "Exchanged to GBP",
            "1200.00",
        ),
        outcome="parsed",
        transaction_type=TransactionType.INCOME,
        merchant="Exchanged to GBP",
        bank_state=BankState.SETTLED,
        reported_balance=Decimal("100.00"),
    ),
    RevolutCase(
        id="completed_card_refund_is_income",
        row=_account_row(
            "Card Refund",
            "2025-10-16 11:53:46",
            "2025-10-17 10:44:51",
            "Rail Operator",
            "420.00",
        ),
        outcome="parsed",
        transaction_type=TransactionType.INCOME,
        merchant="Rail Operator",
        bank_state=BankState.SETTLED,
        reported_balance=Decimal("100.00"),
    ),
    RevolutCase(
        id="negative_uncommon_type_is_expense",
        row=_account_row(
            "Chargeback Reversal",
            "2026-03-10 10:25:30",
            "2026-03-10 10:25:30",
            "Reverted refund for Flower Shop claim",
            "-68.89",
        ),
        outcome="parsed",
        transaction_type=TransactionType.EXPENSE,
        merchant="Reverted refund for Flower Shop claim",
        bank_state=BankState.SETTLED,
        reported_balance=Decimal("100.00"),
    ),
    RevolutCase(
        id="transfer_without_prefix_keeps_description",
        row=_account_row(
            "Transfer",
            "2025-03-31 20:31:38",
            "2025-03-31 20:31:38",
            "Pocket Withdrawal",
            "-328.00",
        ),
        outcome="parsed",
        transaction_type=TransactionType.EXTERNAL_TRANSFER,
        merchant="Pocket Withdrawal",
        bank_state=BankState.SETTLED,
        reported_balance=Decimal("100.00"),
    ),
    RevolutCase(
        # Revolut sometimes drops the leading zero on the hour.
        id="single_digit_hour_is_padded",
        row=_account_row(
            "Card Payment",
            "2026-04-28 7:48:25",
            "2026-04-28 7:48:25",
            "Online Service*Metro",
            "-20.00",
        ),
        outcome="parsed",
        transaction_type=TransactionType.EXPENSE,
        start_date=datetime(2026, 4, 28, 7, 48, 25),
        bank_state=BankState.SETTLED,
        reported_balance=Decimal("100.00"),
    ),
    RevolutCase(
        # Regression: get_transaction_type once used `in "Charge"`, a substring
        # test, so any single character matched and was silently called an
        # expense. With amount 0.00 no sign check can rescue it either.
        id="single_char_type_is_not_a_charge",
        row=_account_row(
            "C",
            "2025-06-01 10:00:00",
            "2025-06-01 10:00:00",
            "Substring Regression",
            "0.00",
        ),
        outcome="failed",
        code=ErrorCode.ROW_UNKNOWN_TRANSACTION_TYPE,
    ),
    RevolutCase(
        id="unknown_state_is_reported",
        row=_account_row(
            "Card Payment",
            "2025-06-02 10:00:00",
            "",
            "Mystery State",
            "-5.00",
            state="SCHEDULED",
            balance="",
        ),
        outcome="failed",
        code=ErrorCode.ROW_UNKNOWN_STATE,
    ),
    RevolutCase(
        id="unparsable_date_is_reported",
        row=_account_row(
            "Card Payment",
            "not-a-date",
            "",
            "Broken Date",
            "-5.00",
        ),
        outcome="failed",
        code=ErrorCode.ROW_VALIDATION_FAILED,
    ),
    RevolutCase(
        # merchant is String(150) in the database.
        id="long_description_is_truncated",
        row=_account_row(
            "Card Payment",
            "2025-06-03 10:00:00",
            "2025-06-03 10:00:00",
            _LONG_DESCRIPTION,
            "-9.99",
        ),
        outcome="parsed",
        transaction_type=TransactionType.EXPENSE,
        merchant=_LONG_DESCRIPTION[:MERCHANT_MAX_LENGTH],
        bank_state=BankState.SETTLED,
        reported_balance=Decimal("100.00"),
    ),
    RevolutCase(
        # Regression: validating the whole row before deciding its Product
        # failed hundreds of rows of the owner's real savings block, whose
        # fields do not all fit the current-account row. A row that is not
        # this account's is dropped on its Product alone, whatever the rest.
        id="a_foreign_product_row_is_skipped_even_if_the_rest_is_unreadable",
        row=_account_row(
            "Transfer",
            "not-a-date",
            "",
            "To pocket GBP Savings from GBP",
            "not-an-amount",
            fee="",
            product=FOREIGN_PRODUCT,
            balance="",
        ),
        outcome="skipped",
        code=SkipReason.FOREIGN_PRODUCT,
    ),
    RevolutCase(
        # A statement re-saved by a spreadsheet in a comma locale writes the
        # decimal mark as a comma. The owner cannot tell which files went
        # through one, so both spellings of the same money read the same.
        id="a_decimal_comma_reads_as_the_decimal_mark",
        row=_account_row(
            "Card Payment",
            "2025-06-04 10:00:00",
            "2025-06-04 10:00:00",
            "Comma Locale Cafe",
            "-12,50",
            fee="0,25",
            balance="87,50",
        ),
        outcome="parsed",
        transaction_type=TransactionType.EXPENSE,
        amount=Decimal("-12.50"),
        fee=Decimal("0.25"),
        bank_state=BankState.SETTLED,
        reported_balance=Decimal("87.50"),
    ),
    RevolutCase(
        # "1,234" is a thousand in one locale and one and a quarter-ish in
        # another. Money is never guessed: the row is refused and named.
        id="a_comma_before_three_digits_is_refused_not_guessed",
        row=_account_row(
            "Card Payment",
            "2025-06-05 10:00:00",
            "2025-06-05 10:00:00",
            "Ambiguous Amount",
            "-1,234",
        ),
        outcome="failed",
        code=ErrorCode.ROW_VALIDATION_FAILED,
    ),
]


SAVING_CASES: list[RevolutCase] = [
    RevolutCase(
        id="deposit_is_internal_transfer",
        row=_saving_row("13 Jul 2025", "Deposit", "", "£2,100.00", "£2,100.00"),
        outcome="parsed",
        transaction_type=TransactionType.INTERNAL_TRANSFER,
        amount=Decimal("2100.00"),
        # The savings export has no State column: a row is in it because it
        # happened. Its Balance is the vault's own figure and not comparable
        # row by row, so no reference is kept.
        bank_state=BankState.SETTLED,
        reported_balance=None,
        # Set explicitly by the parser: the column default only applies at
        # INSERT, and None would end up as the string "None" in the hash.
        fee=Decimal("0"),
        merchant="Deposit",
    ),
    RevolutCase(
        id="withdrawal_is_negative_internal_transfer",
        row=_saving_row(
            "15 Jul 2025", "Withdrawal", "£100.00", "", "£2,000.42"
        ),
        outcome="parsed",
        transaction_type=TransactionType.INTERNAL_TRANSFER,
        amount=Decimal("-100.00"),
        merchant="Withdrawal",
    ),
    RevolutCase(
        id="gross_interest_is_interest",
        row=_saving_row(
            "14 Jul 2025", "Gross Interest", "", "£0.21", "£2,100.21"
        ),
        outcome="parsed",
        transaction_type=TransactionType.INTEREST,
        amount=Decimal("0.21"),
        merchant="Gross Interest",
    ),
    RevolutCase(
        # Revolut writes a four-letter "Sept", which %b does not accept.
        id="four_letter_sept_is_parsed",
        row=_saving_row(
            "1 Sept 2025", "Gross Interest", "", "£0.01", "£106.29"
        ),
        outcome="parsed",
        transaction_type=TransactionType.INTEREST,
        amount=Decimal("0.01"),
        start_date=datetime(2025, 9, 1),
    ),
    RevolutCase(
        id="unknown_saving_operation_is_reported",
        row=_saving_row("1 Aug 2025", "Bonus", "", "£5.00", "£10.00"),
        outcome="failed",
        code=ErrorCode.ROW_UNKNOWN_SAVING_OPERATION,
    ),
    RevolutCase(
        # Would otherwise reach the database as amount=None and kill the whole
        # batch with a NOT NULL violation, with no row to blame.
        id="deposit_without_amount_is_reported",
        row=_saving_row("2 Aug 2025", "Deposit", "", "", "£10.00"),
        outcome="failed",
        code=ErrorCode.ROW_SAVING_AMOUNT_MISSING,
    ),
]


def to_csv_bytes(header: list[str], rows: list[dict[str, str]]) -> bytes:
    """Render rows as a CSV file body, the way the bank would."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=header)
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue().encode("utf-8")


def cases_to_csv(cases: list[RevolutCase], header: list[str]) -> bytes:
    return to_csv_bytes(header, [case.row for case in cases])


def counts(cases: list[RevolutCase]) -> dict[str, int]:
    """Expected parsed/skipped/foreign_product/failed totals for a list of
    cases. A row of another Product has a counter of its own, not a share of
    `skipped`: it is not a row of this account at all."""
    result = {"parsed": 0, "skipped": 0, "foreign_product": 0, "failed": 0}
    for case in cases:
        if case.code is SkipReason.FOREIGN_PRODUCT:
            result["foreign_product"] += 1
        else:
            result[case.outcome] += 1
    return result


# Three byte-identical rows. Savings statements carry no time of day, so a
# genuine export really can repeat the same date/description/amount — real data
# has 52 such groups, up to three deep. Only `occurrence` keeps them apart.
REPEATED_SAVING_ROWS: list[dict[str, str]] = [
    _saving_row("10 Apr 2026", "Withdrawal", "£50.00", "", "£2,050.20"),
    _saving_row("10 Apr 2026", "Withdrawal", "£50.00", "", "£2,000.20"),
    _saving_row("10 Apr 2026", "Withdrawal", "£50.00", "", "£1,950.20"),
]


# A surviving row in another currency. File level, so it is kept out of
# ACCOUNT_CASES: it would abort the upload the e2e test builds from them.
FOREIGN_CURRENCY_CASE = RevolutCase(
    id="foreign_currency_aborts_the_file",
    row=_account_row(
        "Card Payment",
        "2025-07-02 09:00:00",
        "2025-07-02 09:00:00",
        "Cafe Abroad",
        "-9.00",
        currency="EUR",
    ),
    outcome="aborted",
    code=ErrorCode.STATEMENT_CURRENCY_MISMATCH,
)


# One week's statement, the shape the owner actually uploads: a chain that
# closes on its own, with one pending row and one reverted row in it. The
# figures below are what the feature exists to get right - the bank's own
# last balance is 990.00, the banking app would show 988.25, and the reverted
# 5.00 is in neither.
STATEMENT_ROWS: list[dict[str, str]] = [
    _account_row(
        "Transfer",
        "2026-02-01 08:00:00",
        "2026-02-01 08:00:00",
        "To pocket GBP Savings from GBP",
        "-40.00",
        product=FOREIGN_PRODUCT,
        balance="57784.04",
    ),
    _account_row(
        "Topup",
        "2026-02-02 09:00:00",
        "2026-02-02 09:00:00",
        "Payment from ACME PAYROLL LTD",
        "1000.00",
        balance="1000.00",
    ),
    _account_row(
        "Card Payment",
        "2026-02-03 10:00:00",
        "2026-02-03 10:00:00",
        "Coffee Shop",
        "-10.00",
        balance="990.00",
    ),
    _account_row(
        "Card Payment",
        "2026-02-04 11:00:00",
        "",
        "Transit Operator",
        "-1.75",
        state="PENDING",
        balance="",
    ),
    _account_row(
        "Card Payment",
        "2026-02-05 12:00:00",
        "",
        "Streaming Service",
        "-5.00",
        state="REVERTED",
        balance="",
    ),
]

STATEMENT_FOREIGN_ROWS = 1
STATEMENT_IMPORTED_ROWS = 4
STATEMENT_BOOKED = Decimal("990.00")
"""What the bank itself ends the statement on - the reverted 5.00 and the
pending 1.75 are not in it."""

STATEMENT_AVAILABLE = Decimal("988.25")
"""What the banking app shows: booked, less the pending card payment."""

STATEMENT_LAST_DAY = date(2026, 2, 4)
"""The last day the figures are computed to. The file's final row is dated
the 5th, but it is reverted - it never moved money, so nothing is computed
to it. The 4th is the pending card payment, which the available figure
counts."""

STATEMENT_BOOKED_THROUGH = date(2026, 2, 3)
"""How far the history is actually verified against the bank - the last row
the bank booked and printed a balance beside. The pending row on the 4th is
in the available figure but has been checked against nothing, so a
reconciliation must not claim to reach it."""


def diverging_statement() -> list[dict[str, str]]:
    """The same statement with one row's printed balance wrong.

    This is the shape of the defect the feature exists to catch: our running
    figure and the bank's stop agreeing part-way through, and the owner has
    to be told which row rather than that a total is off.
    """
    rows = [dict(row) for row in STATEMENT_ROWS]
    rows[DIVERGING_ROW_INDEX]["Balance"] = "985.00"
    return rows


DIVERGING_ROW_INDEX = 2
"""Zero-based index into STATEMENT_ROWS - the third data row of the file."""

DIVERGING_ROW_NUMBER = DIVERGING_ROW_INDEX + 1
DIVERGING_DIFFERENCE = Decimal("5.00")


# Two rows the bank booked in the same second, in the order it wrote them.
# The second was *started* earlier, so ordering a tie by start date swaps the
# pair - and the running figure disagrees with the bank's for one row before
# agreeing again. Shape taken from the owner's joint statement, where that
# false divergence named a row with nothing wrong with it.
TIED_BOOKING_ROWS: list[dict[str, str]] = [
    _account_row(
        "Topup",
        "2026-03-01 08:00:00",
        "2026-03-01 08:00:00",
        "Payment from ACME PAYROLL LTD",
        "100.00",
        balance="100.00",
    ),
    _account_row(
        "Card Payment",
        "2026-03-02 12:00:00",
        "2026-03-03 06:00:00",
        "Corner Shop",
        "-10.00",
        balance="90.00",
    ),
    _account_row(
        "Card Payment",
        "2026-03-01 09:00:00",
        "2026-03-03 06:00:00",
        "Book Store",
        "-25.00",
        balance="65.00",
    ),
]

UNKNOWN_HEADER = ["Foo", "Bar"]
UNKNOWN_ROWS: list[dict[str, str]] = [
    {"Foo": "1", "Bar": "2"},
    {"Foo": "3", "Bar": "4"},
]
