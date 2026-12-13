"""Balance arithmetic. Pure: no session, no queries, no clock.

This is the one new seam of the balance feature, and every rule about what
counts as money lives here rather than in SQL. The reason is testability, not
taste: "a reverted transaction is in neither figure", "pending is in the
available figure only", "the fee is subtracted" are the rules that are
actually worth protecting, and in this shape they are protected without a
database. At personal-finance volume - on the order of two thousand rows per
account per year - the cost of loading the rows to add them up in Python is
irrelevant, and periodic checkpoints are the agreed escape hatch if it ever
stops being irrelevant.

The Opening Balance is not a parameter here. It is a Transaction of its own
type, so passing it separately *as well* would mean the same figure arriving
by two routes with nothing keeping them in step. An account with no opening
transaction simply starts at zero.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from app.core import BankState
from app.models import Transaction

ZERO = Decimal("0.00")

# The bank states whose money is already in the statement's own balance
# column. A pending card payment is real money leaving the account, but the
# bank has not booked it yet, which is exactly why the two figures differ.
BOOKED_STATES = frozenset({BankState.SETTLED})
AVAILABLE_STATES = frozenset({BankState.SETTLED, BankState.PENDING})


@dataclass(frozen=True, slots=True)
class BalanceFigures:
    """What an account is worth, in the two senses that differ legitimately."""

    booked: Decimal
    """Counting only what the bank has settled. This is the figure the
    statement's own Balance column shows."""

    available: Decimal
    """Counting settled money together with pending card payments. This is
    the figure the banking app shows."""

    computed_through: date | None
    """The date these figures are computed to - the requested date when one
    was given, otherwise the latest date that actually counted. None for an
    account with nothing in it."""

    booked_through: date | None
    """The latest date the bank has actually booked something on.

    Not the same question as `computed_through`, which advances for a pending
    card payment too. Only a booked row has a Reported Balance beside it, so
    only a booked row can have been checked against the bank - which is what
    makes this, and not `computed_through`, the honest answer to "how far is
    this history verified".
    """


@dataclass(frozen=True, slots=True)
class Divergence:
    """The first row where our running figure and the bank's part company."""

    transaction: Transaction
    computed: Decimal
    """What we had after applying this row."""

    reported: Decimal
    """What the bank printed beside it."""

    difference: Decimal
    """computed - reported. The sign says which way we are wrong."""


def effect(transaction: Transaction) -> Decimal:
    """How much this row moved the account.

    The fee is a separate subtraction, not folded into the amount: the
    statement's own chain is `previous + amount - fee == reported`, and it
    holds across 2108 real rows without a single break.
    """
    return transaction.amount - transaction.fee


def moved_money(transaction: Transaction) -> bool:
    """Whether this row belongs in any balance at all.

    Derived from the state sets rather than spelled out as "not reverted", so
    that which states count is stated in exactly one place. Written the other
    way round, excluding reverted here *and* in the sets would mean a change
    to the sets silently left this guard behind - and this guard is also what
    decides the date the figures are computed to.
    """
    return transaction.bank_state in AVAILABLE_STATES


def chain_key(
    transaction: Transaction,
) -> tuple[datetime, bool, int, datetime, int]:
    """The order a balance chain is written in, as a sort key.

    By when the bank booked the row, which is what its own running figure is
    ordered by. A tie - rows booked in the same second - is broken by the
    row's position in its statement, because the file is the only record of
    the order the bank wrote them in; then by start date, then by occurrence.

    A row with no position comes first in a tie: the Opening Balance anchors
    the chain. The `bool` before the position is what puts it there, since
    None does not compare with an int.

    The SQL `CHAIN_ORDER` in `balance_service` is this same order, written
    for the database. Change one, change the other.
    """
    position = transaction.statement_position
    return (
        transaction.completed_date,
        position is not None,
        position or 0,
        transaction.start_date,
        transaction.occurrence,
    )


def compute_balance(
    transactions: Iterable[Transaction],
    as_of: date | None = None,
) -> BalanceFigures:
    """Add up what an account is worth, optionally as it stood on a day.

    `as_of` is end-of-day: everything completed on that date is in, everything
    after it is out. Day granularity rather than finer is deliberate - the
    savings export carries no time of day, so an hour-level answer would be
    fiction. An account with nothing in it answers zero, not an error.
    """
    booked = ZERO
    available = ZERO
    latest: date | None = None
    latest_booked: date | None = None

    for transaction in transactions:
        completed = transaction.completed_date.date()
        if as_of is not None and completed > as_of:
            continue
        if not moved_money(transaction):
            continue

        amount = effect(transaction)
        if transaction.bank_state in BOOKED_STATES:
            booked += amount
            if latest_booked is None or completed > latest_booked:
                latest_booked = completed
        if transaction.bank_state in AVAILABLE_STATES:
            available += amount

        if latest is None or completed > latest:
            latest = completed

    return BalanceFigures(
        booked=booked,
        available=available,
        computed_through=as_of if as_of is not None else latest,
        booked_through=latest_booked,
    )


def find_first_divergence(
    transactions: Sequence[Transaction],
) -> Divergence | None:
    """Walk the bank's own balance chain and find where we stop agreeing.

    This is the payoff of keeping the Reported Balance per row. The bank
    prints a running figure beside every settled row, so re-running our own
    arithmetic alongside it turns "the total is off by 132.93" into "it went
    wrong at this row" - which is the difference between fixing the cause and
    reading a statement of two thousand rows by hand.

    `transactions` must be ordered the way the bank wrote the chain, which is
    by when it booked each row - `completed_date`, not file position. The two
    coincide inside one product's block of a statement, and `completed_date`
    is the one that still holds across several uploads, which file position
    cannot: it only exists inside the file it came from.

    The running figure starts at zero and picks up whatever precedes the
    statement from the transactions themselves - an Opening Balance is a
    settled transaction like any other, so an account adopted mid-life is
    anchored without this function knowing anything about it.

    Rows the bank gives no figure for - pending, reverted, and the whole
    savings format - are passed over rather than treated as a disagreement:
    there is nothing to disagree with.

    Returns None when every row the bank gave a figure for agrees.
    """
    running = ZERO
    for transaction in transactions:
        if transaction.bank_state not in BOOKED_STATES:
            # Not in the bank's booked chain, so it neither moves the running
            # figure nor has anything to be compared against.
            continue

        running += effect(transaction)
        reported = transaction.reported_balance
        if reported is None:
            continue

        if running != reported:
            return Divergence(
                transaction=transaction,
                computed=running,
                reported=reported,
                difference=running - reported,
            )

    return None


def last_reported_balance(
    transactions: Sequence[Transaction],
) -> Decimal | None:
    """The figure the bank last printed for this account.

    The last link of the chain, in the order the caller passed - which is the
    order the bank booked the rows in. Not the largest value: a balance goes
    up and down, so "the biggest one" means nothing.
    """
    for transaction in reversed(transactions):
        if transaction.reported_balance is not None:
            return transaction.reported_balance
    return None


def difference(computed: Decimal, reported: Decimal | None) -> Decimal | None:
    """computed - reported, or None when there is nothing to compare to."""
    return None if reported is None else computed - reported
