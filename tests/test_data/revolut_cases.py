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
from dataclasses import KW_ONLY, dataclass, fields
from datetime import date, datetime
from decimal import Decimal
from enum import Enum, auto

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


class _Unchecked(Enum):
    """Marks a field a case does not care about."""

    UNCHECKED = auto()


UNCHECKED = _Unchecked.UNCHECKED


@dataclass(frozen=True)
class Parsed:
    """The row becomes one transaction. Only the fields given are checked -
    the ones the case is about; the rest are another case's business.

    `reported_balance=None` is a claim ("the bank gave no figure for this
    row"), not an omission, so it is checked like any other value.
    """

    transaction_type: TransactionType
    _: KW_ONLY
    amount: Decimal | _Unchecked = UNCHECKED
    fee: Decimal | _Unchecked = UNCHECKED
    merchant: str | _Unchecked = UNCHECKED
    start_date: datetime | _Unchecked = UNCHECKED
    completed_date: datetime | _Unchecked = UNCHECKED
    bank_state: BankState | _Unchecked = UNCHECKED
    reported_balance: Decimal | None | _Unchecked = UNCHECKED

    def checked_fields(self) -> dict[str, object]:
        """Transaction attribute -> expected value, for the fields given."""
        return {
            field.name: getattr(self, field.name)
            for field in fields(self)
            if getattr(self, field.name) is not UNCHECKED
        }


@dataclass(frozen=True)
class Skipped:
    """The row is left out on purpose, for this reason."""

    reason: SkipReason


@dataclass(frozen=True)
class Failed:
    """The row is refused and reported to the user with this code."""

    code: ErrorCode


Expectation = Parsed | Skipped | Failed


@dataclass(frozen=True)
class RevolutCase:
    """One CSV row plus what the parser must make of it."""

    id: str
    row: dict[str, str]
    expect: Expectation


def account_row(
    *,
    type_: str = "Card Payment",
    product: str = TARGET_PRODUCT,
    started: str = "2025-03-31 19:50:16",
    completed: str = "2025-04-01 18:08:55",
    description: str = "Coffee Shop",
    amount: str = "-12.50",
    fee: str = "0.00",
    currency: str = str(TARGET_CURRENCY),
    state: str = "COMPLETED",
    balance: str = "100.00",
) -> dict[str, str]:
    """A current-account row. The defaults are the plainest row there is: a
    settled card payment on this account, booked a day after it started.
    A case overrides only what it is about."""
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


def saving_row(
    *,
    date: str = "13 Jul 2025",
    description: str = "Deposit",
    money_out: str = "",
    money_in: str = "£2,100.00",
    balance: str = "£2,100.00",
) -> dict[str, str]:
    """A savings-vault row. The defaults are a deposit, written the way the
    bank writes it: pound sign, thousands separator, no time of day."""
    return {
        "Date": date,
        "Description": description,
        "Money out": money_out,
        "Money in": money_in,
        "Balance": balance,
    }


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
    """Positional spelling for the statement fixtures further down, where a
    whole chain is laid out row by row and every column is the point."""
    return account_row(
        type_=type_,
        started=started,
        completed=completed,
        description=description,
        amount=amount,
        state=state,
        fee=fee,
        product=product,
        balance=balance,
        currency=currency,
    )


def _saving_row(
    date: str, description: str, out: str, in_: str, balance: str
) -> dict[str, str]:
    return saving_row(
        date=date,
        description=description,
        money_out=out,
        money_in=in_,
        balance=balance,
    )


# --- Current account rows --------------------------------------------------

# Foreign product: a row of another Product is not this account's money.
# Kept FIRST, because the order is part of the case (see below).
_FOREIGN_PRODUCT: list[RevolutCase] = [
    RevolutCase(
        # Deliberately FIRST in the file. In the owner's real export the
        # foreign Savings block precedes the Current one, so a parser that
        # guessed the product from the first block would pick the wrong one
        # and import 87 rows of money that is not on this account. The filter
        # reads the account's declared Product, never the file.
        id="foreign_product_block_comes_first_and_is_skipped",
        row=account_row(
            type_="Transfer",
            product=FOREIGN_PRODUCT,
            description="To pocket GBP Savings from GBP",
            amount="500.00",
            balance="57784.04",
        ),
        expect=Skipped(SkipReason.FOREIGN_PRODUCT),
    ),
]

# Classification: each Revolut type and sign lands on the right transaction
# type, and the merchant is cut out of the description.
_CLASSIFICATION: list[RevolutCase] = [
    RevolutCase(
        # The default row, checked field by field: the plain mapping every
        # other case relies on.
        id="card_payment_is_expense",
        row=account_row(),
        expect=Parsed(
            TransactionType.EXPENSE,
            amount=Decimal("-12.50"),
            fee=Decimal("0.00"),
            merchant="Coffee Shop",
            start_date=datetime(2025, 3, 31, 19, 50, 16),
            completed_date=datetime(2025, 4, 1, 18, 8, 55),
            bank_state=BankState.SETTLED,
            # The bank printed a figure beside it, so it is kept as the
            # reference a later disagreement is traced against.
            reported_balance=Decimal("100.00"),
        ),
    ),
    RevolutCase(
        # amount is 0.00 and the real value sits in Fee, so neither sign check
        # fires: the explicit "Charge" branch is what classifies this row.
        id="charge_with_zero_amount_is_expense",
        row=account_row(
            type_="Charge",
            description="Premium plan fee",
            amount="0.00",
            fee="7.99",
        ),
        expect=Parsed(
            TransactionType.EXPENSE,
            amount=Decimal("0.00"),
            fee=Decimal("7.99"),
            merchant="Premium plan fee",
        ),
    ),
    RevolutCase(
        id="transfer_naming_own_account_is_internal",
        row=account_row(
            type_="Transfer",
            description="To pocket GBP Savings from GBP",
            amount="500.00",
        ),
        expect=Parsed(
            TransactionType.INTERNAL_TRANSFER,
            merchant="pocket GBP Savings from GBP",
        ),
    ),
    RevolutCase(
        id="transfer_to_person_is_external",
        row=account_row(
            type_="Transfer",
            description="Transfer to Alice Example",
            amount="-150.00",
        ),
        expect=Parsed(
            TransactionType.EXTERNAL_TRANSFER, merchant="Alice Example"
        ),
    ),
    RevolutCase(
        id="transfer_without_prefix_keeps_description",
        row=account_row(
            type_="Transfer",
            description="Pocket Withdrawal",
            amount="-328.00",
        ),
        expect=Parsed(
            TransactionType.EXTERNAL_TRANSFER, merchant="Pocket Withdrawal"
        ),
    ),
    RevolutCase(
        id="topup_strips_payment_from_prefix",
        row=account_row(
            type_="Topup",
            description="Payment from ACME PAYROLL LTD",
            amount="2500.00",
        ),
        expect=Parsed(TransactionType.INCOME, merchant="ACME PAYROLL LTD"),
    ),
    RevolutCase(
        id="positive_exchange_is_income",
        row=account_row(
            type_="Exchange", description="Exchanged to GBP", amount="1200.00"
        ),
        expect=Parsed(TransactionType.INCOME, merchant="Exchanged to GBP"),
    ),
    RevolutCase(
        # The other half of an exchange: pounds leaving for another currency.
        # Same type as the incoming half, so only the sign tells them apart.
        id="negative_exchange_is_expense",
        row=account_row(
            type_="Exchange", description="Exchanged to EUR", amount="-300.00"
        ),
        expect=Parsed(TransactionType.EXPENSE, merchant="Exchanged to EUR"),
    ),
    RevolutCase(
        # A bank fee written into Amount, unlike a Charge whose money sits in
        # the Fee column. No branch of its own: the sign classifies it.
        id="fee_is_expense",
        row=account_row(
            type_="Fee", description="Card delivery fee", amount="-4.99"
        ),
        expect=Parsed(
            TransactionType.EXPENSE,
            amount=Decimal("-4.99"),
            merchant="Card delivery fee",
        ),
    ),
    RevolutCase(
        # A payment to another Revolut user. Not "Transfer", so today it is
        # classified by sign and its description is kept whole - this pins
        # that behaviour, it does not endorse it.
        id="rev_payment_is_expense",
        row=account_row(
            type_="Rev Payment",
            description="To Sam Example",
            amount="-25.00",
        ),
        expect=Parsed(TransactionType.EXPENSE, merchant="To Sam Example"),
    ),
    RevolutCase(
        # Money the bank claws back from a merchant after a disputed card
        # payment: it comes back in, so it is income, like a refund.
        id="card_chargeback_is_income",
        row=account_row(
            type_="Card Chargeback",
            description="Flower Shop",
            amount="68.89",
        ),
        expect=Parsed(TransactionType.INCOME, merchant="Flower Shop"),
    ),
    RevolutCase(
        id="completed_card_refund_is_income",
        row=account_row(
            type_="Card Refund", description="Rail Operator", amount="420.00"
        ),
        expect=Parsed(TransactionType.INCOME, merchant="Rail Operator"),
    ),
    RevolutCase(
        id="negative_uncommon_type_is_expense",
        row=account_row(
            type_="Chargeback Reversal",
            description="Reverted refund for Flower Shop claim",
            amount="-68.89",
        ),
        expect=Parsed(
            TransactionType.EXPENSE,
            merchant="Reverted refund for Flower Shop claim",
        ),
    ),
    RevolutCase(
        # merchant is String(150) in the database.
        id="long_description_is_truncated",
        row=account_row(description=_LONG_DESCRIPTION, amount="-9.99"),
        expect=Parsed(
            TransactionType.EXPENSE,
            merchant=_LONG_DESCRIPTION[:MERCHANT_MAX_LENGTH],
        ),
    ),
]

# Bank state: what the State column means for the balance - pending card
# payments count, pending refunds do not, reverted rows are in no figure.
_BANK_STATE: list[RevolutCase] = [
    RevolutCase(
        # A pending card payment already moves the balance in the Revolut app,
        # so it must be imported, not skipped.
        id="card_payment_pending_is_kept",
        row=account_row(
            started="2026-08-23 04:15:25",
            completed="",
            description="Transit Operator",
            amount="-1.75",
            state="PENDING",
            balance="",
        ),
        expect=Parsed(
            TransactionType.EXPENSE,
            amount=Decimal("-1.75"),
            # Completed Date is blank -> falls back to Started Date.
            completed_date=datetime(2026, 8, 23, 4, 15, 25),
            # Pending: the bank has not booked it, so it is in the available
            # figure only and the bank gives no balance to compare against.
            bank_state=BankState.PENDING,
            reported_balance=None,
        ),
    ),
    RevolutCase(
        # Defensive, not observed: Revolut leaves Balance blank on every
        # pending row in the real export. The rule is "the booked chain only
        # has a figure for a row the bank has booked", and that must hold
        # because it is the rule, not because the export happens to agree -
        # a stray figure here would be a reference the chain cannot use.
        id="a_balance_printed_on_a_pending_row_is_not_a_reference",
        row=account_row(
            completed="",
            description="Transit Operator",
            amount="-2.20",
            state="PENDING",
            balance="97.80",
        ),
        expect=Parsed(
            TransactionType.EXPENSE,
            bank_state=BankState.PENDING,
            reported_balance=None,
        ),
    ),
    RevolutCase(
        # A refund is only real once it completes.
        id="card_refund_pending_is_skipped",
        row=account_row(
            type_="Card Refund",
            completed="",
            description="Pet Store",
            amount="2.06",
            state="PENDING",
            balance="",
        ),
        expect=Skipped(SkipReason.PENDING_REFUND),
    ),
    RevolutCase(
        id="reverted_row_falls_back_to_start_date",
        row=account_row(
            started="2025-04-01 10:13:08",
            completed="",
            description="Streaming Service",
            amount="-1.01",
            state="REVERTED",
            balance="",
        ),
        expect=Parsed(
            TransactionType.EXPENSE,
            completed_date=datetime(2025, 4, 1, 10, 13, 8),
            # Reverted money never moved. The row stays in the history so the
            # owner can see the payment was cancelled; it is in no balance.
            bank_state=BankState.REVERTED,
            reported_balance=None,
        ),
    ),
]

# Money formats: every way the owner's files write an amount reads as the
# same money, and an amount that could be read two ways is never guessed.
_MONEY_FORMATS: list[RevolutCase] = [
    RevolutCase(
        # A statement re-saved by a spreadsheet in a comma locale writes the
        # decimal mark as a comma. The owner cannot tell which files went
        # through one, so both spellings of the same money read the same.
        id="a_decimal_comma_reads_as_the_decimal_mark",
        row=account_row(
            description="Comma Locale Cafe",
            amount="-12,50",
            fee="0,25",
            balance="87,50",
        ),
        expect=Parsed(
            TransactionType.EXPENSE,
            amount=Decimal("-12.50"),
            fee=Decimal("0.25"),
            reported_balance=Decimal("87.50"),
        ),
    ),
    RevolutCase(
        # The personal export writes some amounts with no decimals at all,
        # in the same file as decimal commas. A whole number is plain money,
        # not something the comma rule may touch.
        id="a_whole_number_amount_reads_as_whole_pounds",
        row=account_row(
            type_="Topup",
            description="Payment from Alex Example",
            amount="500",
            balance="600",
        ),
        expect=Parsed(
            TransactionType.INCOME,
            amount=Decimal("500"),
            reported_balance=Decimal("600"),
        ),
    ),
    RevolutCase(
        # "1,234" is a thousand in one locale and one and a quarter-ish in
        # another. Money is never guessed: the row is refused and named.
        id="a_comma_before_three_digits_is_refused_not_guessed",
        row=account_row(description="Ambiguous Amount", amount="-1,234"),
        expect=Failed(ErrorCode.ROW_VALIDATION_FAILED),
    ),
]

# Dates: the timestamp spellings Revolut actually writes all parse.
_DATES: list[RevolutCase] = [
    RevolutCase(
        # Revolut sometimes drops the leading zero on the hour.
        id="single_digit_hour_is_padded",
        row=account_row(
            started="2026-04-28 7:48:25",
            completed="2026-04-28 7:48:25",
            description="Online Service*Metro",
            amount="-20.00",
        ),
        expect=Parsed(
            TransactionType.EXPENSE,
            start_date=datetime(2026, 4, 28, 7, 48, 25),
        ),
    ),
]

# Failures: a row the parser cannot read is refused with a code that says
# why, and the rest of the file still imports.
_FAILURES: list[RevolutCase] = [
    RevolutCase(
        id="unknown_state_is_reported",
        row=account_row(
            completed="",
            description="Mystery State",
            amount="-5.00",
            state="SCHEDULED",
            balance="",
        ),
        expect=Failed(ErrorCode.ROW_UNKNOWN_STATE),
    ),
    RevolutCase(
        id="unparsable_date_is_reported",
        row=account_row(
            started="not-a-date",
            completed="",
            description="Broken Date",
            amount="-5.00",
        ),
        expect=Failed(ErrorCode.ROW_VALIDATION_FAILED),
    ),
]

# Regressions: one case per bug that reached the owner, named after the
# mistake, so it cannot come back quietly.
_REGRESSIONS: list[RevolutCase] = [
    RevolutCase(
        # get_transaction_type once used `in "Charge"`, a substring test, so
        # any single character matched and was silently called an expense.
        # With amount 0.00 no sign check can rescue it either.
        id="single_char_type_is_not_a_charge",
        row=account_row(
            type_="C", description="Substring Regression", amount="0.00"
        ),
        expect=Failed(ErrorCode.ROW_UNKNOWN_TRANSACTION_TYPE),
    ),
    RevolutCase(
        # Validating the whole row before deciding its Product failed
        # hundreds of rows of the owner's real savings block, whose fields do
        # not all fit the current-account row. A row that is not this
        # account's is dropped on its Product alone, whatever the rest.
        id="a_foreign_product_row_is_skipped_even_if_the_rest_is_unreadable",
        row=account_row(
            type_="Transfer",
            product=FOREIGN_PRODUCT,
            started="not-a-date",
            completed="",
            description="To pocket GBP Savings from GBP",
            amount="not-an-amount",
            fee="",
            balance="",
        ),
        expect=Skipped(SkipReason.FOREIGN_PRODUCT),
    ),
]

ACCOUNT_CASES: list[RevolutCase] = [
    *_FOREIGN_PRODUCT,
    *_CLASSIFICATION,
    *_BANK_STATE,
    *_MONEY_FORMATS,
    *_DATES,
    *_FAILURES,
    *_REGRESSIONS,
]


# --- Savings vault rows ----------------------------------------------------
# The savings export has no State or Product column, so its sections are
# fewer: what each operation is, its date spelling, and its failures.

# Classification: the three operations a vault statement contains.
_SAVING_CLASSIFICATION: list[RevolutCase] = [
    RevolutCase(
        id="deposit_is_internal_transfer",
        row=saving_row(),
        expect=Parsed(
            TransactionType.INTERNAL_TRANSFER,
            amount=Decimal("2100.00"),
            # Set explicitly by the parser: the column default only applies
            # at INSERT, and None would end up as the string "None" in the
            # hash.
            fee=Decimal("0"),
            merchant="Deposit",
            # The savings export has no State column: a row is in it because
            # it happened. Its Balance is the vault's own figure and not
            # comparable row by row, so no reference is kept.
            bank_state=BankState.SETTLED,
            reported_balance=None,
        ),
    ),
    RevolutCase(
        id="withdrawal_is_negative_internal_transfer",
        row=saving_row(
            date="15 Jul 2025",
            description="Withdrawal",
            money_out="£100.00",
            money_in="",
            balance="£2,000.42",
        ),
        expect=Parsed(
            TransactionType.INTERNAL_TRANSFER,
            amount=Decimal("-100.00"),
            merchant="Withdrawal",
        ),
    ),
    RevolutCase(
        id="gross_interest_is_interest",
        row=saving_row(
            date="14 Jul 2025",
            description="Gross Interest",
            money_in="£0.21",
            balance="£2,100.21",
        ),
        expect=Parsed(
            TransactionType.INTEREST,
            amount=Decimal("0.21"),
            merchant="Gross Interest",
        ),
    ),
]

# Dates: the vault's own date spelling.
_SAVING_DATES: list[RevolutCase] = [
    RevolutCase(
        # Revolut writes a four-letter "Sept", which %b does not accept.
        id="four_letter_sept_is_parsed",
        row=saving_row(
            date="1 Sept 2025",
            description="Gross Interest",
            money_in="£0.01",
            balance="£106.29",
        ),
        expect=Parsed(
            TransactionType.INTEREST,
            amount=Decimal("0.01"),
            start_date=datetime(2025, 9, 1),
        ),
    ),
]

# Failures: a vault row the parser cannot place is refused and named.
_SAVING_FAILURES: list[RevolutCase] = [
    RevolutCase(
        id="unknown_saving_operation_is_reported",
        row=saving_row(
            date="1 Aug 2025",
            description="Bonus",
            money_in="£5.00",
            balance="£10.00",
        ),
        expect=Failed(ErrorCode.ROW_UNKNOWN_SAVING_OPERATION),
    ),
    RevolutCase(
        # Would otherwise reach the database as amount=None and kill the whole
        # batch with a NOT NULL violation, with no row to blame.
        id="deposit_without_amount_is_reported",
        row=saving_row(date="2 Aug 2025", money_in="", balance="£10.00"),
        expect=Failed(ErrorCode.ROW_SAVING_AMOUNT_MISSING),
    ),
]

SAVING_CASES: list[RevolutCase] = [
    *_SAVING_CLASSIFICATION,
    *_SAVING_DATES,
    *_SAVING_FAILURES,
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
        match case.expect:
            case Parsed():
                result["parsed"] += 1
            case Skipped(reason=SkipReason.FOREIGN_PRODUCT):
                result["foreign_product"] += 1
            case Skipped():
                result["skipped"] += 1
            case Failed():
                result["failed"] += 1
    return result


# Three byte-identical rows. Savings statements carry no time of day, so a
# genuine export really can repeat the same date/description/amount — real data
# has 52 such groups, up to three deep. Only `occurrence` keeps them apart.
REPEATED_SAVING_ROWS: list[dict[str, str]] = [
    _saving_row("10 Apr 2026", "Withdrawal", "£50.00", "", "£2,050.20"),
    _saving_row("10 Apr 2026", "Withdrawal", "£50.00", "", "£2,000.20"),
    _saving_row("10 Apr 2026", "Withdrawal", "£50.00", "", "£1,950.20"),
]


# A surviving row in another currency. File level, not row level: this row
# makes the whole upload unimportable, so it raises instead of failing one
# row, and it is kept out of ACCOUNT_CASES - it would abort the upload the e2e
# test builds from them.
FOREIGN_CURRENCY_CASE = RevolutCase(
    id="foreign_currency_aborts_the_file",
    row=account_row(description="Cafe Abroad", amount="-9.00", currency="EUR"),
    expect=Failed(ErrorCode.STATEMENT_CURRENCY_MISMATCH),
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
