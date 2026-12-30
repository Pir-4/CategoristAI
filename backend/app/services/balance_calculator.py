"""Balance arithmetic. Pure: no session, no queries, no clock.

`read_chain` is the interface: Transactions in, in any order, one reading of
the Balance Chain out. Every rule about what counts as money, and the order
the chain is written in, lives behind it rather than in SQL or in a caller.

The reason is testability, not taste: "a reverted transaction is in neither
figure", "pending is in the available figure only", "the fee is subtracted"
are the rules worth protecting, and in this shape they are protected without
a database. At personal-finance volume - on the order of two thousand rows
per account per year - loading the rows to add them up in Python costs
nothing, and periodic checkpoints are the agreed escape hatch if it ever
does.

The Opening Balance is not a parameter here. It is a Transaction of its own
type, so passing it separately *as well* would mean the same figure arriving
by two routes with nothing keeping them in step. An account with no opening
transaction simply starts at zero.

The calculator sorts for itself, so the chain order has exactly one copy and
a caller cannot hand it a chain in the wrong order. No query orders rows for
it: a second copy in SQL is a second place for the order to go wrong.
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


@dataclass(frozen=True, slots=True)
class ReconciliationFigures:
    """What a Reconciliation records, worked out from one reading.

    Field for field the columns of `Reconciliation`, so the record is built
    from this without anybody re-deriving a difference on the way.
    """

    computed_booked: Decimal
    reported_booked: Decimal | None
    computed_available: Decimal
    reported_available: Decimal
    booked_difference: Decimal | None
    available_difference: Decimal
    reconciled_through: datetime | None


@dataclass(frozen=True, slots=True)
class ChainReading:
    """One Balance Chain, read: what it adds up to and whether the bank agrees.

    Every field comes from the same ordered chain, which is why an edit to a
    row shows up in the figures and in the divergence on the next read
    without anything being rebuilt.
    """

    chain: tuple[Transaction, ...]
    """The Transactions in Balance Chain order - every one handed in that
    completed by `as_of`, including the reverted rows that count in no
    figure: they are still part of what the bank listed."""

    figures: BalanceFigures

    reported_booked: Decimal | None
    """The Reported Balance of the chain's last booked row. None when that
    row carries none - the savings format, also after rows of an account
    export: their last figure is the bank's word on an earlier day."""

    booked_difference: Decimal | None
    """computed booked - reported_booked. None when there is no reference,
    which is not the same as agreeing."""

    divergence: Divergence | None
    """The first row where the two running figures part company."""

    def reconcile(self, reported_available: Decimal) -> ReconciliationFigures:
        """The record of confirming this chain against the banking app.

        `reported_available` is the figure the owner read in their app - the
        reference a statement cannot give, because it does not know about a
        card payment the bank has not booked yet.
        """
        booked_through = self.figures.booked_through
        return ReconciliationFigures(
            computed_booked=self.figures.booked,
            reported_booked=self.reported_booked,
            computed_available=self.figures.available,
            reported_available=reported_available,
            booked_difference=self.booked_difference,
            available_difference=self.figures.available - reported_available,
            # How far the history is actually checked against the bank: the
            # end of the *booked* chain, not of the figures. A pending card
            # payment moves the available figure, but the bank has printed no
            # balance beside it, so nothing about it has been verified.
            #
            # Not the day it was confirmed either: a statement downloaded on
            # Sunday ends on Friday, and both dates are kept.
            reconciled_through=(
                datetime.combine(booked_through, datetime.min.time())
                if booked_through is not None
                else None
            ),
        )


def read_chain(
    transactions: Iterable[Transaction],
    as_of: date | None = None,
) -> ChainReading:
    """Read an account's Balance Chain, optionally as it stood on a day.

    The order the Transactions arrive in does not matter: they are put in
    Balance Chain order here, which is the only place that order is written.

    `as_of` is end-of-day: everything completed on that date is in,
    everything after it is out - of the figures, the divergence and the
    Reported Balance alike, so all three describe the same chain. Day
    granularity rather than finer is deliberate: the savings export carries
    no time of day, so an hour-level answer would be fiction. An account with
    nothing in it reads as zero, not as an error.
    """
    chain = tuple(
        transaction
        for transaction in sorted(transactions, key=_chain_key)
        if as_of is None or transaction.completed_date.date() <= as_of
    )
    figures = _figures(chain, as_of)
    reported_booked = _final_reported_balance(chain)
    return ChainReading(
        chain=chain,
        figures=figures,
        reported_booked=reported_booked,
        booked_difference=(
            None
            if reported_booked is None
            else figures.booked - reported_booked
        ),
        divergence=_first_divergence(chain),
    )


def newest_purchase_first(
    transactions: Iterable[Transaction],
) -> list[Transaction]:
    """Transactions as a banking app lists them: by Purchase Day, the last
    made first, and of those made at one moment the last booked first, the
    Balance Chain backwards.

    For reading only: a payment is found by when it was made, while the
    Balance is counted in the order the bank booked it.
    """
    return sorted(
        transactions,
        key=lambda each: (each.start_date, _chain_key(each)),
        reverse=True,
    )


def _effect(transaction: Transaction) -> Decimal:
    """How much this row moved the account.

    The fee is a separate subtraction, not folded into the amount: the
    statement's own chain is `previous + amount - fee == reported`, and it
    holds across 2108 real rows without a single break.
    """
    return transaction.amount - transaction.fee


def _moved_money(transaction: Transaction) -> bool:
    """Whether this row belongs in any balance at all.

    Derived from the state sets rather than spelled out as "not reverted", so
    that which states count is stated in exactly one place. Written the other
    way round, excluding reverted here *and* in the sets would mean a change
    to the sets silently left this guard behind - and this guard is also what
    decides the date the figures are computed to.
    """
    return transaction.bank_state in AVAILABLE_STATES


def _chain_key(
    transaction: Transaction,
) -> tuple[datetime, bool, int, datetime, int]:
    """The order a Balance Chain is written in, as a sort key.

    By when the bank booked the row, which is what its own running figure is
    ordered by. A tie - rows booked in the same second - is broken by the
    row's position in its statement, because the file is the only record of
    the order the bank wrote them in. Breaking it by start date instead once
    swapped such a pair, and the divergence report named a row with nothing
    wrong with it. Then by start date, then by occurrence, for rows imported
    before positions were kept.

    A row with no position comes first in a tie: the Opening Balance anchors
    the chain. The `bool` before the position is what puts it there, since
    None does not compare with an int.
    """
    position = transaction.statement_position
    return (
        transaction.completed_date,
        position is not None,
        position or 0,
        transaction.start_date,
        transaction.occurrence,
    )


def _figures(
    chain: Sequence[Transaction], as_of: date | None
) -> BalanceFigures:
    """Add up what the chain is worth, in both senses."""
    booked = ZERO
    available = ZERO
    latest: date | None = None
    latest_booked: date | None = None

    for transaction in chain:
        if not _moved_money(transaction):
            continue

        completed = transaction.completed_date.date()
        amount = _effect(transaction)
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


def _first_divergence(chain: Sequence[Transaction]) -> Divergence | None:
    """Walk the bank's own running figure and find where we stop agreeing.

    This is the payoff of keeping the Reported Balance per row. The bank
    prints a running figure beside every settled row, so re-running our own
    arithmetic alongside it turns "the total is off by 132.93" into "it went
    wrong at this row" - which is the difference between fixing the cause and
    reading a statement of two thousand rows by hand.

    The running figure starts at zero and picks up whatever precedes the
    statement from the transactions themselves - an Opening Balance is a
    settled transaction like any other, so an account adopted mid-life is
    anchored without this function knowing anything about it.

    Rows the bank gives no figure for - pending, reverted, and the whole
    savings format - are passed over rather than treated as a disagreement:
    there is nothing to disagree with.
    """
    running = ZERO
    for transaction in chain:
        if transaction.bank_state not in BOOKED_STATES:
            # Not in the bank's booked chain, so it neither moves the running
            # figure nor has anything to be compared against.
            continue

        running += _effect(transaction)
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


def _final_reported_balance(chain: Sequence[Transaction]) -> Decimal | None:
    """The bank's figure for the same rows the Booked Balance counts: the one
    beside the last booked row, if it has one.

    Not the largest value - a balance goes up and down, so "the biggest one"
    means nothing - and not the last figure found anywhere: once a booked row
    without one follows it, it speaks of an earlier day, and the difference
    would be the money moved since.
    """
    for transaction in reversed(chain):
        if transaction.bank_state in BOOKED_STATES:
            return transaction.reported_balance
    return None
