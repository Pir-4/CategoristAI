"""One statement, read into the chain the bank wrote.

This is the seam statement-level behaviour is tested at: bytes in, a
Statement out, no UploadFile, no session. The upload flow reads through the
same function, so a unit test on a statement exercises the path production
runs rather than a copy of it.

The balance arithmetic stays in `balance_calculator`. A caller hands it
`statement.transactions`, which are already in chain order.
"""

import time
from collections import defaultdict
from dataclasses import dataclass

import structlog

from app.core import elapsed_ms
from app.models import Account, Transaction
from app.schemas.upload import UploadIssue
from app.services.balance_calculator import chain_key
from app.services.csv_service import split_csv
from app.services.institution_parser import ParsedTransaction, get_parser

logger = structlog.get_logger(__name__)


def identity_key(transaction: Transaction) -> tuple:
    """The columns that decide whether two rows are the same transaction.

    Mirrors the unique constraint on Transaction; `occurrence` is appended by
    the caller once it knows how many identical rows came before.
    """
    return (
        transaction.account_id,
        transaction.start_date,
        transaction.merchant,
        transaction.amount,
        transaction.fee,
    )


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
    def chain(self) -> list[ParsedTransaction]:
        """The parsed rows in the order the bank booked them (`chain_key`).

        Not the file order: a row started early and completed late sits
        early in the file but late in the chain, and the bank's running
        balance follows the chain.
        """
        return sorted(self.parsed, key=lambda item: chain_key(item.transaction))

    @property
    def transactions(self) -> list[Transaction]:
        """The chain's Transactions - what the balance calculator takes."""
        return [item.transaction for item in self.chain]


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

    parser = get_parser(account.institution, account, accounts)
    parser.prepare(parsed_csv.header)
    outcome = parser.parse(parsed_csv.rows)

    # Numbered in file order, before anything sorts the rows: file order is
    # stable, so the same file always produces the same occurrence numbers -
    # which is what keeps a re-upload idempotent.
    seen: dict[tuple, int] = defaultdict(int)
    for item in outcome.parsed:
        transaction = item.transaction
        transaction.account_id = account.id
        key = identity_key(transaction)
        transaction.occurrence = seen[key]
        seen[key] += 1
        if transaction.occurrence:
            logger.debug(
                "csv.row.repeated",
                row_number=item.row.number,
                occurrence=transaction.occurrence,
            )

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
