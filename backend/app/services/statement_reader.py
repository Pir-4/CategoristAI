"""One statement, read into the Transactions the bank listed.

This is the seam statement-level behaviour is tested at: bytes in, a
Statement out, no UploadFile, no session. The upload flow reads through the
same function, so a unit test on a statement exercises the path production
runs rather than a copy of it.

The balance arithmetic stays in `balance_calculator`: a caller hands
`statement.transactions` to `read_chain`, which puts them in Balance Chain
order itself.
"""

import time
from dataclasses import dataclass

import structlog

from app.core import TransactionType, elapsed_ms
from app.models import Account, Transaction
from app.schemas.upload import UploadIssue
from app.services.csv_service import split_csv
from app.services.institution_parser import ParsedTransaction, parse_statement
from app.services.transaction_identity import number_occurrences

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Statement:
    """Everything one file said, sorted into what became of each row."""

    parsed: list[ParsedTransaction]
    """The rows that became Transactions, in the order the file lists them -
    the order the owner reads the statement in, and the one reports keep."""

    skipped: list[UploadIssue]
    foreign_product: list[UploadIssue]
    failed: list[UploadIssue]
    total_rows: int
    """Every data row in the file, whatever became of it."""

    has_internal_errors: bool
    """Some row failed on a bug of ours rather than on bad data - the rule is
    `ParseOutcome.has_internal_errors`, carried over, not restated."""

    @property
    def transactions(self) -> list[Transaction]:
        """The parsed rows' Transactions, in file order."""
        return [item.transaction for item in self.parsed]


def _mark_internal_transfers(
    parsed: list[ParsedTransaction], account: Account, accounts: list[Account]
) -> None:
    """Make a transfer internal when its other end is a tracked Account.

    ADR-0004: both ends must be Accounts the owner tracks, whoever legally
    owns them, and the other end is recognised by one of its Aliases in the
    merchant. A closed Account still counts: an old statement must import
    the same way after its other end was closed. The upload account itself is
    never the other end: money cannot move from an account to itself, so its
    own alias in its own row - its owner's name, say - is a person, not a
    pocket.

    Decided here rather than by each institution's format, because the rule
    is about the owner's Accounts, not about any bank's export.
    """
    aliases = [
        alias
        for other in accounts
        if other is not account
        for alias in other.aliases
    ]
    for item in parsed:
        transaction = item.transaction
        if (
            transaction.transaction_type
            is not TransactionType.EXTERNAL_TRANSFER
        ):
            continue
        if any(alias in transaction.merchant for alias in aliases):
            transaction.transaction_type = TransactionType.INTERNAL_TRANSFER


def read_statement(
    content: bytes,
    account: Account,
    accounts: list[Account],
    filename: str | None = None,
) -> Statement:
    """Split, parse and number one statement read into `account`.

    `accounts` is every Account the owner has - what makes a transfer
    internal. `filename` only travels into errors and the log line.

    Logs counts, never row values: the parser already logs the rows it has a
    reason to, under the rules of the logging standard, and a statement-level
    line has nothing to add to that but the totals.
    """
    started = time.perf_counter()
    parsed_csv = split_csv(content, filename=filename)

    outcome = parse_statement(parsed_csv, account)
    _mark_internal_transfers(outcome.parsed, account, accounts)

    for item in outcome.parsed:
        item.transaction.account_id = account.id
    # Numbered in file order, before anything sorts the rows: file order is
    # stable, so the same file always produces the same occurrence numbers -
    # which is what keeps a re-upload idempotent.
    number_occurrences(outcome.parsed)

    statement = Statement(
        parsed=outcome.parsed,
        skipped=outcome.skipped,
        foreign_product=outcome.foreign_product,
        failed=outcome.failed,
        total_rows=len(parsed_csv.rows),
        has_internal_errors=outcome.has_internal_errors,
    )
    log_event = logger.warning if statement.failed else logger.info
    log_event(
        "csv.parse.done",
        total_rows=statement.total_rows,
        parsed=len(statement.parsed),
        skipped=len(statement.skipped),
        foreign_product=len(statement.foreign_product),
        failed=len(statement.failed),
        duration_ms=elapsed_ms(started),
    )
    return statement
