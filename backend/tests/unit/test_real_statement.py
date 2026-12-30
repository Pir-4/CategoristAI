"""The balance promises, checked on the owner's real bank statements.

Every rule has its synthetic case in `tests/test_data/balance_cases.py`. This
test exists because a synthetic statement only proves what its author thought
of: the feature was built to close a real gap of 132.93 between a derived
balance and the bank's, and only the real statement can show that it closed.

Local only. `tests/test_data/private/` is gitignored, so on CI and on a fresh
clone there is nothing to read and the test skips with a reason saying so.

Privacy, because the statements are real:
  * the files are read by this test at runtime and by nothing else;
  * logging is switched off while they are parsed - the parser logs whole
    rows at debug level, and pytest prints captured logs on a failure;
  * no plain `assert` touches the data. Pytest explains a failed assert by
    printing the repr of every sub-expression - `len(outcome.failed)` prints
    the list, `found.difference` prints the Divergence and its Transaction -
    and those reprs carry raw rows and merchants. Every check is an explicit
    `pytest.fail` whose message is built from row numbers, column names and
    totals only. This was learnt by leaking a real row; keep it that way.

Pure, like the rest of `tests/unit/`: the statement goes through
`read_statement`, the seam an upload reads a file through, and then through
the calculator, without a database.
"""

import logging
from collections.abc import Iterator
from datetime import datetime, time
from decimal import Decimal
from pathlib import Path

import pytest

from app.core import BankState, Currency, Institution, setup_logging
from app.models import Account, Transaction
from app.services.account_service import build_opening_transaction
from app.services.balance_calculator import read_chain
from app.services.csv_service import split_csv
from app.services.institution_parser.revolut import RevolutAccountFormat
from app.services.statement_reader import read_statement

PRIVATE_DIR = Path(__file__).resolve().parents[1] / "test_data" / "private"
STATEMENTS = sorted(PRIVATE_DIR.glob("*.csv")) if PRIVATE_DIR.is_dir() else []

# The personal account's Product, spelled as the export spells it. A real
# export also carries the savings block, which the parser filters out.
PERSONAL_PRODUCT = "Current"

ABSENT = (
    "private statements absent: put the bank's CSV exports in "
    "tests/test_data/private/ to run this locally"
)


@pytest.fixture
def silenced_logs() -> Iterator[None]:
    """No log line about a real row may reach pytest's failure report.

    `setup_logging` first: it routes structlog through stdlib logging, which
    is what `logging.disable` silences. Unconfigured, structlog prints
    straight to stdout and the switch below would do nothing - so this must
    not depend on some other module having configured it already.
    """
    setup_logging()
    logging.disable(logging.CRITICAL)
    try:
        yield
    finally:
        logging.disable(logging.NOTSET)


def _personal_chain(index: int) -> list[Transaction]:
    """The statement's personal rows in chain order, after the Opening Balance
    when the export starts later than the account does. Read through
    `read_statement` - the function an upload reads a file through, so the
    order checked here is the order the app computes the balance in.

    The splitter is called first only to choose the Account: whether the
    export carries a chain at all, and in which currency. Parsing, numbering
    and ordering are all `read_statement`'s.
    """
    # Hidden from the traceback: pytest prints every frame's arguments and
    # this one's locals hold the file's path and rows.
    __tracebackhide__ = True
    content = STATEMENTS[index].read_bytes()
    csv = split_csv(content, filename=None)
    if not RevolutAccountFormat.matches(csv.header):
        pytest.skip("a savings export: the bank prints no chain to check")

    currency = next(
        (
            row.data.get("Currency")
            for row in csv.rows
            if row.data.get("Product") == PERSONAL_PRODUCT
        ),
        None,
    )
    if currency is None:
        pytest.skip(f"no {PERSONAL_PRODUCT} rows in this export")

    account = Account(
        name="auto_test_real",
        institution=Institution.REVOLUT,
        aliases=[],
        product=PERSONAL_PRODUCT,
        currency=Currency(currency),
    )
    statement = read_statement(content, account, [account])

    if statement.failed:
        # Column names only - never the values in them.
        pytest.fail(
            f"{len(statement.failed)} rows failed to parse, first: "
            + ", ".join(
                f"row {issue.row_number} ({issue.code}, {issue.field_name})"
                for issue in statement.failed[:10]
            )
        )
    chain = list(read_chain(statement.transactions).chain)
    opening = _opening_balance(account, chain)
    return chain if opening is None else [opening, *chain]


def _opening_balance(
    account: Account, chain: list[Transaction]
) -> Transaction | None:
    """What the account held before the first row, for an export that starts
    in the middle of its history: the figure its owner would state when
    adding it. None for an export that starts from nothing.

    Read off the first figure the bank printed, so that one row proves
    nothing here; every later one still has to agree with the bank's.
    """
    held = Decimal("0")
    for transaction in chain:
        if transaction.bank_state is not BankState.SETTLED:
            continue
        held -= transaction.amount - transaction.fee
        if transaction.reported_balance is not None:
            held += transaction.reported_balance
            break
    if held == 0:
        return None
    first_day = chain[0].completed_date.date()
    return build_opening_transaction(
        account.id, held, datetime.combine(first_day, time.min)
    )


@pytest.mark.parametrize(
    "index",
    # An index, not the path: pytest prints a failing test's arguments, and
    # the file names are the owner's business.
    list(range(len(STATEMENTS)))
    or [pytest.param(None, marks=pytest.mark.skip(reason=ABSENT))],
    ids=[f"statement_{n}" for n in range(1, len(STATEMENTS) + 1)] or ["none"],
)
def test_the_real_statement_closes_and_its_defect_is_caught(
    index: int, silenced_logs: None
):
    transactions = _personal_chain(index)

    def row(index: int) -> str:
        return f"row {transactions[index].statement_position}"

    # Promise 1: the Booked Balance is the bank's own last figure - not
    # 132.93 away from it, which is what counting reverted rows produced.
    reading = read_chain(transactions)
    booked = reading.figures.booked
    reported = reading.reported_booked
    if reported is None:
        pytest.fail("the statement printed no balance at all")
    if booked != reported:
        pytest.fail(
            f"booked {booked} vs the bank's {reported}, "
            f"off by {booked - reported}"
        )
    # ...and it agrees row by row, not only in total. Without this, the
    # divergence asserted below could be an older break and not the defect.
    clean = reading.divergence
    if clean is not None:
        at = next(
            i for i, t in enumerate(transactions) if t is clean.transaction
        )
        pytest.fail(
            f"the chain breaks at {row(at)} by {clean.difference} "
            "before any defect was re-enacted"
        )

    # Promise 2: the defect the feature exists to catch is caught. Re-enact
    # it - reverted rows counted as real money - and the report must name the
    # first settled row with a figure after the first reverted row: a reverted
    # row carries no Reported Balance, so it cannot be named itself.
    reverted = [
        i
        for i, t in enumerate(transactions)
        if t.bank_state is BankState.REVERTED
    ]
    if not reverted:
        pytest.skip("no reverted rows on this statement to re-enact on")

    first_reverted = reverted[0]
    expected_at = next(
        (
            i
            for i in range(first_reverted + 1, len(transactions))
            if transactions[i].bank_state is BankState.SETTLED
            and transactions[i].reported_balance is not None
        ),
        None,
    )
    if expected_at is None:
        pytest.fail(
            f"no settled row with a figure follows {row(first_reverted)}"
        )
    # Every reverted row before the one named is folded into the gap.
    expected_gap = sum(
        (
            transactions[i].amount - transactions[i].fee
            for i in reverted
            if i < expected_at
        ),
        Decimal("0"),
    )

    for i in reverted:
        transactions[i].bank_state = BankState.SETTLED
    found = read_chain(transactions).divergence

    if found is None:
        pytest.fail("counting reverted rows went unnoticed")
    found_at = next(
        i for i, t in enumerate(transactions) if t is found.transaction
    )
    if found_at != expected_at:
        pytest.fail(
            f"reported at {row(found_at)}, expected {row(expected_at)} - "
            f"the first settled row after the reverted {row(first_reverted)}"
        )
    if found.difference != expected_gap:
        pytest.fail(f"off by {found.difference}, expected {expected_gap}")
