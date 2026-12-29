"""Balance cases — the single source of truth for the calculator's rules.

Defined once as data and parametrized, following the prior art of the Revolut
case table. Each case names one behaviour, so a failure says what broke rather
than which function did.

The transactions are real `Transaction` objects that are never saved. The
calculator reads model attributes and nothing else, so this needs no database
and no mock - and a mock here would encode a belief about the model that could
quietly stop matching it.
"""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from app.core import BankState, TransactionType
from app.models import Transaction

# A fee the bank really charges, on the one row type that carries one.
PLAN_FEE = Decimal("7.99")

# The six reverted rows on the owner's real statement came to this, and the
# importer counted every penny of it as money that had moved. It is the
# difference between a derived balance of -90.91 and the bank's own 42.02.
# The regression cases below are named after that mistake.
REVERTED_TOTAL = Decimal("132.93")


def tr(
    amount: str,
    *,
    fee: str = "0.00",
    state: BankState = BankState.SETTLED,
    completed: str = "2026-01-10 12:00:00",
    kind: TransactionType = TransactionType.EXPENSE,
    reported: str | None = None,
    merchant: str = "auto_test_row",
) -> Transaction:
    """One unsaved transaction, shaped the way the importer produces them."""
    when = datetime.fromisoformat(completed)
    return Transaction(
        start_date=when,
        completed_date=when,
        amount=Decimal(amount),
        fee=Decimal(fee),
        merchant=merchant,
        transaction_type=kind,
        bank_state=state,
        reported_balance=None if reported is None else Decimal(reported),
        raw_data={},
    )


def opening(amount: str, *, on: str = "2026-01-01 00:00:00") -> Transaction:
    return tr(
        amount,
        completed=on,
        kind=TransactionType.OPENING_BALANCE,
        merchant="Opening balance",
    )


@dataclass(frozen=True)
class BalanceCase:
    """Transactions in, two figures out."""

    id: str
    transactions: list[Transaction]
    booked: Decimal
    available: Decimal
    as_of: date | None = None

    computed_through: date | None = None
    """Always stated, including when it is None - the field is part of the
    answer, so "whatever it happens to be" protects nothing."""

    booked_through: date | None = None

    reported_booked: Decimal | None = None
    """The bank's figure `booked` may be compared with."""


BALANCE_CASES: list[BalanceCase] = [
    BalanceCase(
        # The statement's own chain is `previous + amount - fee == reported`,
        # which holds across 2108 real rows without a break. Adding the fee,
        # or ignoring it, breaks every row after the first one that has one.
        id="a_fee_is_subtracted_not_added",
        transactions=[tr("0.00", fee=str(PLAN_FEE))],
        booked=-PLAN_FEE,
        available=-PLAN_FEE,
        computed_through=date(2026, 1, 10),
        booked_through=date(2026, 1, 10),
    ),
    BalanceCase(
        # The live defect this whole feature exists to fix.
        id="a_reverted_transaction_is_in_neither_figure",
        transactions=[
            tr("-10.00"),
            tr(f"-{REVERTED_TOTAL}", state=BankState.REVERTED),
        ],
        booked=Decimal("-10.00"),
        available=Decimal("-10.00"),
        computed_through=date(2026, 1, 10),
        booked_through=date(2026, 1, 10),
    ),
    BalanceCase(
        # A pending card payment has already left the banking app's figure
        # but the bank has not booked it, so the two figures differ for a
        # perfectly good reason - which is why both are returned.
        #
        # Dated a day later than the settled row on purpose: it is what makes
        # `booked_through` and `computed_through` different numbers, and a
        # reconciliation may only ever claim the booked one.
        id="a_pending_card_payment_is_in_the_available_figure_only",
        transactions=[
            tr("-10.00", completed="2026-01-10 12:00:00"),
            tr(
                "-1.75",
                state=BankState.PENDING,
                completed="2026-01-11 12:00:00",
            ),
        ],
        booked=Decimal("-10.00"),
        available=Decimal("-11.75"),
        computed_through=date(2026, 1, 11),
        booked_through=date(2026, 1, 10),
    ),
    BalanceCase(
        id="the_opening_balance_anchors_the_count",
        transactions=[opening("500.00"), tr("-10.00")],
        booked=Decimal("490.00"),
        available=Decimal("490.00"),
        computed_through=date(2026, 1, 10),
        booked_through=date(2026, 1, 10),
    ),
    BalanceCase(
        # An account whose statement covers its whole life needs no anchor.
        id="without_an_opening_balance_the_count_starts_at_zero",
        transactions=[tr("-10.00")],
        booked=Decimal("-10.00"),
        available=Decimal("-10.00"),
        computed_through=date(2026, 1, 10),
        booked_through=date(2026, 1, 10),
    ),
    BalanceCase(
        id="an_empty_account_is_worth_zero_rather_than_failing",
        transactions=[],
        booked=Decimal("0.00"),
        available=Decimal("0.00"),
        computed_through=None,
    ),
    BalanceCase(
        # End of day, not a moment: the savings export carries no time of
        # day, so anything finer would be fiction.
        id="as_of_includes_everything_completed_on_that_day",
        transactions=[
            tr("100.00", completed="2026-01-10 00:00:01"),
            tr("10.00", completed="2026-01-10 23:59:59"),
            tr("1000.00", completed="2026-01-11 00:00:01"),
        ],
        booked=Decimal("110.00"),
        available=Decimal("110.00"),
        as_of=date(2026, 1, 10),
        computed_through=date(2026, 1, 10),
        booked_through=date(2026, 1, 10),
    ),
    BalanceCase(
        # Asking about a day before the account had any movement is a fair
        # question, not an error: the answer is what it was anchored at.
        id="a_date_before_the_history_answers_the_opening_balance",
        transactions=[
            opening("500.00", on="2026-01-01 00:00:00"),
            tr("-10.00", completed="2026-01-10 12:00:00"),
        ],
        booked=Decimal("500.00"),
        available=Decimal("500.00"),
        as_of=date(2026, 1, 5),
        # The answer is computed to the day that was asked about...
        computed_through=date(2026, 1, 5),
        # ...but the bank has booked nothing since the anchor itself.
        booked_through=date(2026, 1, 1),
    ),
    BalanceCase(
        # A vault that took an account export and then its own export, which
        # prints no comparable figure. The last one printed is about the day
        # before the later rows, so comparing with it would show the money
        # moved since as a difference.
        id="a_reported_balance_older_than_the_last_booked_row_is_no_reference",
        transactions=[
            tr(
                "100.00",
                reported="100.00",
                completed="2026-01-10 12:00:00",
            ),
            tr("25.00", completed="2026-01-11 00:00:00"),
        ],
        booked=Decimal("125.00"),
        available=Decimal("125.00"),
        computed_through=date(2026, 1, 11),
        booked_through=date(2026, 1, 11),
        reported_booked=None,
    ),
]


@dataclass(frozen=True)
class DivergenceCase:
    """A chain in the order the bank wrote it, and where it should break."""

    id: str
    transactions: list[Transaction] = field(default_factory=list)
    diverges_at: int | None = None
    """Index into `transactions`. None means every row the bank gave a figure
    for agrees with ours."""

    difference: Decimal | None = None


def chain_with_a_reverted_row(reverted_as: BankState) -> list[Transaction]:
    """A short chain with one reverted row in it, stamped `reverted_as`.

    One chain for both halves of the regression pair below, so the only thing
    that differs between "agrees" and "diverges" is how the reverted row is
    treated - which is exactly the mistake being guarded against. Like every
    reverted row on a real statement, it carries no Reported Balance.
    """
    return [
        opening("100.00"),
        tr("-10.00", reported="90.00"),
        tr(f"-{REVERTED_TOTAL}", state=reverted_as),
        tr("-10.00", reported="80.00"),
    ]


DIVERGENCE_CASES: list[DivergenceCase] = [
    DivergenceCase(
        id="an_agreeing_chain_reports_nothing",
        transactions=[
            tr("100.00", reported="100.00"),
            tr("-10.00", reported="90.00"),
            tr("0.00", fee=str(PLAN_FEE), reported="82.01"),
        ],
    ),
    DivergenceCase(
        # The point of keeping the bank's figure per row: the owner is told
        # which row to look at, not that a two-thousand-row total is off.
        id="a_single_corrupted_row_is_found_at_its_position",
        transactions=[
            tr("100.00", reported="100.00"),
            tr("-10.00", reported="90.00"),
            tr("-5.00", reported="80.00"),  # bank says 85.00
            tr("-5.00", reported="80.00"),
        ],
        diverges_at=2,
        difference=Decimal("5.00"),
    ),
    DivergenceCase(
        # Pending, reverted and every savings row carry no figure. Treating
        # their absence as a disagreement would report a divergence on a
        # perfectly healthy statement.
        id="rows_the_bank_gave_no_figure_for_are_passed_over",
        transactions=[
            tr("100.00", reported="100.00"),
            tr("-1.75", state=BankState.PENDING),
            tr("-50.00", state=BankState.REVERTED),
            tr("-10.00"),  # savings format: settled, no reported balance
            tr("-10.00", reported="80.00"),
        ],
    ),
    DivergenceCase(
        # Regression, named after the mistake: counting reverted rows as real
        # money is exactly what made the derived balance disagree with the
        # bank by 132.93. With them excluded the chain closes; let them in and
        # the next settled row stops agreeing.
        id="reverted_rows_are_not_money_and_the_chain_still_closes",
        transactions=chain_with_a_reverted_row(BankState.REVERTED),
    ),
    DivergenceCase(
        # The other half of the pair: the defect itself, re-enacted. A
        # reverted row has no Reported Balance, so the report cannot name it;
        # the first place the bank's figure and ours part company is the next
        # settled row that has one - and by exactly the reverted amount.
        id="a_reverted_row_counted_as_money_diverges_at_the_next_settled_row",
        transactions=chain_with_a_reverted_row(BankState.SETTLED),
        diverges_at=3,
        difference=-REVERTED_TOTAL,
    ),
]


def link(
    name: str,
    *,
    completed: str = "2026-03-04 06:00:00",
    started: str = "2026-03-01 09:00:00",
    position: int | None = None,
    occurrence: int = 0,
) -> Transaction:
    """One link of a chain, with only the fields that decide its place."""
    transaction = tr("-1.00", completed=completed, merchant=name)
    transaction.start_date = datetime.fromisoformat(started)
    transaction.statement_position = position
    transaction.occurrence = occurrence
    return transaction


@dataclass(frozen=True)
class ChainOrderCase:
    """Links handed over in the wrong order, and the order the chain has.

    The input is always the order a broken key would keep: the sort is
    stable, so a key that ties two links leaves them as given, and the case
    goes red rather than passing by luck.
    """

    id: str
    links: list[Transaction]
    chain: list[str]
    """Merchant names, in the order the bank wrote them."""


CHAIN_ORDER_CASES: list[ChainOrderCase] = [
    ChainOrderCase(
        # The running balance follows booking, not the file or the start.
        id="earlier_booking_comes_first",
        links=[
            link(
                "booked_second",
                completed="2026-03-05 10:00:00",
                started="2026-03-01 10:00:00",
                position=1,
            ),
            link(
                "booked_first",
                completed="2026-03-02 08:00:00",
                started="2026-03-02 08:00:00",
                position=2,
            ),
        ],
        chain=["booked_first", "booked_second"],
    ),
    ChainOrderCase(
        # The joint statement's shape: booked in the same second, the second
        # one started earlier. Breaking the tie by start date swapped them
        # once, and the divergence report named a row with nothing wrong.
        id="same_second_tie_follows_the_statement_not_the_start",
        links=[
            link("written_second", started="2026-03-01 09:00:00", position=3),
            link("written_first", started="2026-03-02 12:00:00", position=2),
        ],
        chain=["written_first", "written_second"],
    ),
    ChainOrderCase(
        # The Opening Balance has no file to have a position in, and it
        # anchors the chain.
        id="row_without_position_comes_first_in_a_tie",
        links=[
            link("from_file", started="2026-03-01 08:00:00", position=1),
            link("opening", started="2026-03-04 06:00:00", position=None),
        ],
        chain=["opening", "from_file"],
    ),
    ChainOrderCase(
        # Rows imported before positions were kept.
        id="without_positions_a_tie_falls_back_to_start",
        links=[
            link("started_second", started="2026-03-02 09:00:00"),
            link("started_first", started="2026-03-01 09:00:00"),
        ],
        chain=["started_first", "started_second"],
    ),
    ChainOrderCase(
        # Start date outranks occurrence: a counter numbers identical rows,
        # it says nothing about rows that started at different times.
        id="without_positions_start_outranks_occurrence",
        links=[
            link("started_second", started="2026-03-02 09:00:00"),
            link("started_first", started="2026-03-01 09:00:00", occurrence=1),
        ],
        chain=["started_first", "started_second"],
    ),
    ChainOrderCase(
        # Identical in everything else, so only the counter says which came
        # first.
        id="identical_rows_without_positions_follow_occurrence",
        links=[
            link("second_copy", occurrence=1),
            link("first_copy", occurrence=0),
        ],
        chain=["first_copy", "second_copy"],
    ),
]
