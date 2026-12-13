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

Pure, like the rest of `tests/unit/`: the statement goes through the same
CSV splitter and parser an upload does, and then through the calculator,
without a database.
"""

import logging
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest

from app.core import BankState, Currency, Institution, setup_logging
from app.models import Account
from app.services.balance_calculator import (
    compute_balance,
    effect,
    find_first_divergence,
    last_reported_balance,
)
from app.services.csv_service import split_csv
from app.services.institution_parser import ParsedTransaction, get_parser
from app.services.institution_parser.revolut import RevolutAccountRow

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


def _personal_chain(index: int) -> list[ParsedTransaction]:
    """The statement's personal rows, parsed, in the order the bank booked
    them - the order the app reads a chain in (`CHAIN_ORDER`).

    Ties in booking time are broken by the row's position in the file, as
    `CHAIN_ORDER` breaks them - the joint statement is how that rule was
    found to be needed.
    """
    # Hidden from the traceback: pytest prints every frame's arguments and
    # this one's locals hold the file's path and rows.
    __tracebackhide__ = True
    parsed = split_csv(STATEMENTS[index].read_bytes(), filename=None)
    if not RevolutAccountRow.matches(parsed.header):
        pytest.skip("a savings export: the bank prints no chain to check")

    currency = next(
        (
            row.data.get("Currency")
            for row in parsed.rows
            if row.data.get("Product") == PERSONAL_PRODUCT
        ),
        None,
    )
    if currency is None:
        pytest.skip(f"no {PERSONAL_PRODUCT} rows in this export")

    account = Account(
        name="auto_test_real",
        institution=Institution.REVOLUT,
        institution_acc_name="auto_test_real",
        product=PERSONAL_PRODUCT,
        currency=Currency(currency),
    )
    parser = get_parser(Institution.REVOLUT, account, [account])
    parser.prepare(parsed.header)
    outcome = parser.parse(parsed.rows)

    if outcome.failed:
        # Column names only - never the values in them.
        pytest.fail(
            f"{len(outcome.failed)} rows failed to parse, first: "
            + ", ".join(
                f"row {issue.row_number} ({issue.code}, {issue.field_name})"
                for issue in outcome.failed[:10]
            )
        )
    return sorted(
        outcome.parsed,
        key=lambda item: (
            item.transaction.completed_date,
            item.transaction.statement_position,
            item.transaction.start_date,
        ),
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
    chain = _personal_chain(index)
    transactions = [item.transaction for item in chain]

    def row(index: int) -> str:
        return f"row {chain[index].row.number}"

    # Promise 1: the Booked Balance is the bank's own last figure - not
    # 132.93 away from it, which is what counting reverted rows produced.
    booked = compute_balance(transactions).booked
    reported = last_reported_balance(transactions)
    if reported is None:
        pytest.fail("the statement printed no balance at all")
    if booked != reported:
        pytest.fail(
            f"booked {booked} vs the bank's {reported}, "
            f"off by {booked - reported}"
        )
    # ...and it agrees row by row, not only in total. Without this, the
    # divergence asserted below could be an older break and not the defect.
    clean = find_first_divergence(transactions)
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
        (effect(transactions[i]) for i in reverted if i < expected_at),
        Decimal("0"),
    )

    for i in reverted:
        transactions[i].bank_state = BankState.SETTLED
    found = find_first_divergence(transactions)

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
