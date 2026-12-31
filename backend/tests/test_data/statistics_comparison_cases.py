"""A month against a Typical Month: the cases.

The household and its Categories are those of `statistics_cases`: Groceries,
Rent and Cinema are spending, Salary income, Broker savings. Expected values
are worked out by hand from the amounts, never copied from the code.

Months are written "2026-03", and TODAY is 20 May 2026.
"""

from dataclasses import dataclass, field, replace
from datetime import date
from uuid import uuid4

from app.core import ComparedTo, EntryKind, LeftOutReason
from app.models import Account, Spread
from app.services.statistics_calculator import Money
from tests.test_data.statistics_cases import TODAY, money


def _account(
    name: str, start: date | None = None, *, is_active: bool = True
) -> Account:
    return Account(
        id=uuid4(), name=name, filing_start=start, is_active=is_active
    )


def on(day: str, amount: str, category: str | None = "Groceries") -> Money:
    """Money of `EVERYDAY` on a day of 2026, written "03-14"."""
    return money(
        amount,
        category,
        day=date.fromisoformat(f"2026-{day}"),
        account_id=EVERYDAY.id,
    )


EVERYDAY = _account("Everyday", date(2026, 1, 1))
_LATER = _account("Later", date(2026, 2, 2))
_NO_START = _account("No start")
_VAULT = _account("Vault")
_CLOSED = _account("Closed", date(2026, 1, 1), is_active=False)
_CLOSED_EARLIER = _account("Closed earlier", is_active=False)

Checked = dict[Account, date | None]


@dataclass(frozen=True)
class DataThroughCase:
    id: str
    accounts: list[Account]
    checked: Checked
    """The Accounts with something to file, and the day each is reconciled
    through."""
    day: date | None
    behind: list[str] = field(default_factory=list)


_14 = date(2026, 5, 14)
_10 = date(2026, 5, 10)

DATA_THROUGH_CASES: list[DataThroughCase] = [
    DataThroughCase(
        id="the_earliest_account_is_behind",
        accounts=[EVERYDAY, _LATER],
        checked={EVERYDAY: _14, _LATER: _10},
        day=_10,
        behind=["Later"],
    ),
    DataThroughCase(
        id="nobody_is_behind_when_all_go_as_far",
        accounts=[EVERYDAY, _LATER],
        checked={EVERYDAY: _14, _LATER: _14},
        day=_14,
    ),
    DataThroughCase(
        id="an_account_with_nothing_to_file_holds_nobody_back",
        accounts=[EVERYDAY, _VAULT],
        checked={EVERYDAY: _14},
        day=_14,
    ),
    DataThroughCase(
        id="an_account_that_is_not_shown_holds_nobody_back",
        accounts=[EVERYDAY],
        checked={EVERYDAY: _14, _LATER: _10},
        day=_14,
    ),
    DataThroughCase(
        # It gets no more statements.
        id="a_closed_account_holds_nobody_back",
        accounts=[EVERYDAY, _CLOSED],
        checked={EVERYDAY: _14, _CLOSED: date(2026, 2, 3)},
        day=_14,
    ),
    DataThroughCase(
        id="closed_accounts_alone_go_as_far_as_the_last_of_them",
        accounts=[_CLOSED_EARLIER, _CLOSED],
        checked={_CLOSED_EARLIER: date(2026, 2, 3), _CLOSED: _10},
        day=_10,
    ),
    DataThroughCase(
        id="an_account_with_nothing_booked_leaves_it_unknown",
        accounts=[EVERYDAY, _LATER],
        checked={EVERYDAY: _14, _LATER: None},
        day=None,
        behind=["Later"],
    ),
    DataThroughCase(
        id="with_nothing_to_file_there_is_no_such_day",
        accounts=[_VAULT],
        checked={},
        day=None,
    ),
]


LeftOut = tuple[str, LeftOutReason, list[str]]


@dataclass(frozen=True)
class FullMonthsCase:
    id: str
    full: list[str]
    left_out: list[LeftOut] = field(default_factory=list)
    accounts: list[Account] = field(default_factory=lambda: [EVERYDAY])
    checked: Checked = field(default_factory=lambda: {EVERYDAY: _14})
    money: list[Money] = field(default_factory=list)
    today: date = TODAY


FULL_MONTHS_CASES: list[FullMonthsCase] = [
    FullMonthsCase(
        # A month without any money is one: nothing was spent in it.
        id="every_month_over_since_the_filing_start",
        full=["2026-01", "2026-02", "2026-03", "2026-04"],
    ),
    # It starts on or after the Filing Start of every Account with something
    # to file.
    FullMonthsCase(
        id="a_month_an_account_is_filed_from_later_is_not",
        accounts=[EVERYDAY, _LATER],
        checked={EVERYDAY: _14, _LATER: _14},
        full=["2026-03", "2026-04"],
        left_out=[
            ("2026-01", LeftOutReason.FILED_FROM_LATER, ["Later"]),
            ("2026-02", LeftOutReason.FILED_FROM_LATER, ["Later"]),
        ],
    ),
    # Without one an Account is filed from the beginning, so the month of its
    # first Transaction is as full as those after it.
    FullMonthsCase(
        id="without_a_filing_start_the_month_of_the_first_payment_is_full",
        accounts=[_NO_START],
        checked={_NO_START: _14},
        money=[
            money("-1.00", day=date(2026, 2, 9), account_id=_NO_START.id),
        ],
        full=["2026-02", "2026-03", "2026-04"],
    ),
    FullMonthsCase(
        # Bought in January and paid back in March: nothing says that the
        # Account was in use before.
        id="a_purchase_paid_back_later_makes_no_month_before_that_full",
        accounts=[_NO_START],
        checked={_NO_START: _14},
        money=[
            replace(
                money("-1.00", day=date(2026, 1, 9), account_id=_NO_START.id),
                kind=EntryKind.PURCHASE,
                paid_back=date(2026, 3, 9),
            ),
            money("-1.00", day=date(2026, 4, 9), account_id=_NO_START.id),
        ],
        full=["2026-03", "2026-04"],
    ),
    FullMonthsCase(
        id="nor_do_the_months_a_later_payment_covers",
        accounts=[_NO_START],
        checked={_NO_START: _14},
        money=[
            money(
                "-90.00",
                day=date(2026, 3, 9),
                account_id=_NO_START.id,
                spread=Spread(3, date(2026, 1, 1)),
            ),
        ],
        full=["2026-03", "2026-04"],
    ),
    FullMonthsCase(
        # A Filing Start of its own does not make it one that is filed.
        id="an_account_with_nothing_to_file_leaves_no_month_out",
        accounts=[EVERYDAY, _LATER],
        full=["2026-01", "2026-02", "2026-03", "2026-04"],
    ),
    # It ends on or before the day the data goes through.
    FullMonthsCase(
        id="a_month_the_data_reaches_the_last_day_of_is_full",
        checked={EVERYDAY: date(2026, 4, 30)},
        full=["2026-01", "2026-02", "2026-03", "2026-04"],
    ),
    FullMonthsCase(
        id="a_month_the_data_ends_in_is_not",
        accounts=[_CLOSED, EVERYDAY, _LATER],
        checked={
            _CLOSED: date(2026, 1, 31),
            EVERYDAY: date(2026, 4, 29),
            _LATER: _14,
        },
        full=["2026-03"],
        left_out=[
            ("2026-01", LeftOutReason.FILED_FROM_LATER, ["Later"]),
            ("2026-02", LeftOutReason.FILED_FROM_LATER, ["Later"]),
            ("2026-04", LeftOutReason.DATA_ENDS_EARLIER, ["Everyday"]),
        ],
    ),
    FullMonthsCase(
        id="nor_is_any_month_while_nothing_is_booked",
        checked={EVERYDAY: None},
        today=date(2026, 2, 5),
        full=[],
        left_out=[("2026-01", LeftOutReason.DATA_ENDS_EARLIER, ["Everyday"])],
    ),
    FullMonthsCase(
        id="the_current_month_is_not_even_on_its_last_day",
        checked={EVERYDAY: date(2026, 2, 28)},
        today=date(2026, 2, 28),
        full=["2026-01"],
    ),
    # It has nothing left to file.
    FullMonthsCase(
        id="a_month_with_money_not_filed_is_not",
        money=[on("02-28", "-5.00", None), on("03-01", "5.00", None)],
        full=["2026-01", "2026-04"],
        left_out=[
            ("2026-02", LeftOutReason.NOT_FILED, ["Everyday"]),
            ("2026-03", LeftOutReason.NOT_FILED, ["Everyday"]),
        ],
    ),
    # Such as a card checked by a shop: it would change no figure.
    FullMonthsCase(
        id="an_amount_of_nothing_is_not_left_to_file",
        money=[on("02-28", "0.00", None)],
        full=["2026-01", "2026-02", "2026-03", "2026-04"],
    ),
    FullMonthsCase(
        id="nothing_ever_filed_has_no_months",
        accounts=[_VAULT],
        checked={},
        full=[],
    ),
]


@dataclass(frozen=True)
class ComparisonCase:
    id: str
    money: list[Money]
    compared_to: ComparedTo
    waits_for_data: bool = False
    """Whether it is compared to nothing for want of statements alone."""
    months: list[str] = field(default_factory=list)
    """Those it is compared to."""
    through: date | None = None
    changes: list[tuple[str, str, str, str]] = field(default_factory=list)
    """Category, this month, usual and the difference, the largest first."""
    spending: tuple[str, str, str] | None = None
    accounts: list[Account] = field(default_factory=lambda: [EVERYDAY])
    month: date = TODAY
    checked: date = _14
    """What `EVERYDAY` is reconciled through: it alone has something to file."""
    today: date = TODAY


_FOUR = ["2026-01", "2026-02", "2026-03", "2026-04"]
_MARCH = date(2026, 3, 1)
_WHOLE_MARCH = date(2026, 3, 31)

COMPARISON_CASES: list[ComparisonCase] = [
    # The Typical Month: the median over the full months.
    ComparisonCase(
        # January to April: 10, nothing, 30, 50. Nothing is a zero: without
        # it the median would be 30.00.
        id="a_month_with_nothing_spent_is_a_zero_in_the_median",
        money=[
            on("01-02", "-10.00"),
            on("03-02", "-30.00"),
            on("04-02", "-50.00"),
            on("05-02", "-25.00"),
        ],
        compared_to=ComparedTo.TYPICAL_MONTH,
        months=_FOUR,
        through=_14,
        changes=[("Groceries", "25.00", "20.00", "5.00")],
        spending=("25.00", "20.00", "5.00"),
    ),
    ComparisonCase(
        # The median of 101, 102, 25103 and 104; their mean is above 6000. Nor
        # is it the 102.50 that the medians of the Categories add up to.
        id="one_very_large_payment_does_not_move_the_total",
        money=[
            on("01-02", "-101.00"),
            on("02-02", "-102.00"),
            on("03-02", "-103.00"),
            on("03-03", "-25000.00", "Rent"),
            on("04-02", "-104.00"),
            on("05-02", "-103.00"),
        ],
        compared_to=ComparedTo.TYPICAL_MONTH,
        months=_FOUR,
        through=_14,
        changes=[("Groceries", "103.00", "102.50", "0.50")],
        spending=("103.00", "103.00", "0.00"),
    ),
    ComparisonCase(
        # 10.00 and 10.01 have 10.005 between them.
        id="the_median_is_rounded_to_whole_pennies",
        money=[
            on("01-02", "-10.00"),
            on("02-02", "-10.01"),
            on("04-02", "-99.00"),
        ],
        compared_to=ComparedTo.TYPICAL_MONTH,
        months=_FOUR,
        through=_14,
        changes=[("Groceries", "0.00", "10.00", "-10.00")],
        spending=("0.00", "10.00", "-10.00"),
    ),
    ComparisonCase(
        # April is full, and the usual is of the three before it: with its own
        # 90.00 among them it would be 25.00.
        id="a_full_month_is_not_in_its_own_typical_month",
        month=date(2026, 4, 1),
        money=[
            on("01-02", "-10.00"),
            on("02-02", "-20.00"),
            on("03-02", "-30.00"),
            on("04-02", "-90.00"),
        ],
        compared_to=ComparedTo.TYPICAL_MONTH,
        months=["2026-01", "2026-02", "2026-03"],
        through=date(2026, 4, 30),
        changes=[("Groceries", "90.00", "20.00", "70.00")],
        spending=("90.00", "20.00", "70.00"),
    ),
    ComparisonCase(
        # January to March are full, which leaves two beside March itself.
        id="nor_does_it_count_towards_the_three",
        month=_MARCH,
        checked=_WHOLE_MARCH,
        today=date(2026, 4, 2),
        money=[on("02-02", "-20.00"), on("03-02", "-30.00")],
        compared_to=ComparedTo.PREVIOUS_MONTH,
        months=["2026-02"],
        through=_WHOLE_MARCH,
        changes=[("Groceries", "30.00", "20.00", "10.00")],
        spending=("30.00", "20.00", "10.00"),
    ),
    # Only as many days of the others as this one has.
    ComparisonCase(
        # The 14th is in and the 15th is not, in every month; a payment not
        # booked yet is past the day the data goes through.
        id="a_month_in_progress_is_compared_through_the_same_day",
        money=[
            *(on(f"0{month}-14", "-10.00") for month in range(1, 5)),
            *(on(f"0{month}-15", "-70.00") for month in range(1, 5)),
            on("05-14", "-12.00"),
            on("05-15", "-40.00"),
        ],
        compared_to=ComparedTo.TYPICAL_MONTH,
        months=_FOUR,
        through=_14,
        changes=[("Groceries", "12.00", "10.00", "2.00")],
        spending=("12.00", "10.00", "2.00"),
    ),
    ComparisonCase(
        id="a_shorter_month_is_taken_to_its_end",
        month=_MARCH,
        checked=date(2026, 3, 30),
        today=date(2026, 3, 31),
        money=[
            on("02-28", "-20.00"),
            # Not in February's thirty days: it has 28.
            on("03-01", "-5.00"),
            on("03-30", "-50.00"),
        ],
        compared_to=ComparedTo.PREVIOUS_MONTH,
        months=["2026-02"],
        through=date(2026, 3, 30),
        changes=[("Groceries", "55.00", "20.00", "35.00")],
        spending=("55.00", "20.00", "35.00"),
    ),
    ComparisonCase(
        # February's 28 days beside all 31 of January.
        id="a_month_that_is_over_is_compared_whole",
        month=date(2026, 2, 9),
        checked=date(2026, 3, 3),
        today=date(2026, 3, 5),
        money=[on("01-31", "-20.00"), on("02-28", "-50.00")],
        compared_to=ComparedTo.PREVIOUS_MONTH,
        months=["2026-01"],
        through=date(2026, 2, 28),
        changes=[("Groceries", "50.00", "20.00", "30.00")],
        spending=("50.00", "20.00", "30.00"),
    ),
    ComparisonCase(
        # 100.00 a month, made before the Filing Start. Over fourteen days it
        # is 45.08 of the 31-day months, 49.98 of February, 46.62 of April.
        id="a_spread_payment_is_compared_by_its_parts",
        money=[
            money(
                "-1200.00",
                "Rent",
                day=date(2025, 12, 10),
                account_id=EVERYDAY.id,
                spread=Spread(12, date(2025, 12, 1)),
            )
        ],
        compared_to=ComparedTo.TYPICAL_MONTH,
        months=_FOUR,
        through=_14,
        changes=[("Rent", "45.08", "45.85", "-0.77")],
        spending=("45.08", "45.85", "-0.77"),
    ),
    # Before three full months: the previous one, or nothing.
    ComparisonCase(
        # January and February are full. March is not, and is used all the same.
        id="before_three_full_months_it_is_the_previous_one",
        month=date(2026, 4, 1),
        checked=date(2026, 4, 30),
        today=date(2026, 4, 30),
        money=[
            on("02-02", "-99.00"),
            on("03-02", "-30.00"),
            on("03-02", "-1.00", None),
            on("04-02", "-50.00"),
        ],
        compared_to=ComparedTo.PREVIOUS_MONTH,
        months=["2026-03"],
        through=date(2026, 4, 30),
        changes=[("Groceries", "50.00", "30.00", "20.00")],
        spending=("50.00", "30.00", "20.00"),
    ),
    ComparisonCase(
        id="three_full_months_are_enough",
        month=date(2026, 4, 1),
        checked=date(2026, 4, 9),
        today=date(2026, 4, 9),
        money=[on("03-02", "-30.00"), on("04-02", "-50.00")],
        compared_to=ComparedTo.TYPICAL_MONTH,
        months=["2026-01", "2026-02", "2026-03"],
        through=date(2026, 4, 9),
        changes=[("Groceries", "50.00", "0.00", "50.00")],
        spending=("50.00", "0.00", "50.00"),
    ),
    ComparisonCase(
        id="the_first_month_has_nothing_to_be_compared_to",
        month=date(2026, 1, 1),
        checked=date(2026, 1, 20),
        today=date(2026, 1, 20),
        money=[on("01-02", "-10.00")],
        compared_to=ComparedTo.NOTHING,
    ),
    ComparisonCase(
        # Four full months are behind it.
        id="a_month_the_data_does_not_reach_waits_for_it",
        checked=date(2026, 4, 30),
        money=[on("05-02", "-10.00")],
        compared_to=ComparedTo.NOTHING,
        waits_for_data=True,
    ),
    ComparisonCase(
        id="the_first_month_would_have_nothing_with_the_data_either",
        month=date(2026, 1, 1),
        checked=date(2025, 12, 31),
        today=date(2026, 1, 2),
        money=[on("01-02", "-10.00")],
        compared_to=ComparedTo.NOTHING,
    ),
    ComparisonCase(
        # Its Filing Start in February cuts no month short.
        id="an_account_with_nothing_to_file_leaves_a_month_to_compare_to",
        accounts=[EVERYDAY, _LATER],
        month=date(2026, 2, 9),
        checked=date(2026, 2, 28),
        today=date(2026, 3, 5),
        money=[on("01-31", "-20.00"), on("02-28", "-50.00")],
        compared_to=ComparedTo.PREVIOUS_MONTH,
        months=["2026-01"],
        through=date(2026, 2, 28),
        changes=[("Groceries", "50.00", "20.00", "30.00")],
        spending=("50.00", "20.00", "30.00"),
    ),
    ComparisonCase(
        id="nor_has_a_month_before_the_filing_start",
        month=date(2025, 12, 1),
        money=[on("01-02", "-10.00")],
        compared_to=ComparedTo.NOTHING,
    ),
    # The changes: every Kind the way the table shows it, the furthest first
    # whichever way it went, and none that is as usual.
    ComparisonCase(
        id="the_largest_difference_is_first_whichever_way_it_went",
        month=_MARCH,
        checked=_WHOLE_MARCH,
        today=date(2026, 4, 2),
        money=[
            on("02-02", "-30.00"),
            on("02-03", "-100.00", "Rent"),
            on("02-04", "-20.00", "Cinema"),
            on("02-05", "2000.00", "Salary"),
            on("03-02", "-35.00"),
            on("03-04", "-20.00", "Cinema"),
            on("03-05", "1950.00", "Salary"),
            on("03-06", "-10.00", "Broker"),
            # January is left out, so that there is no Typical Month.
            on("01-02", "-1.00", None),
        ],
        compared_to=ComparedTo.PREVIOUS_MONTH,
        months=["2026-02"],
        through=_WHOLE_MARCH,
        changes=[
            ("Rent", "0.00", "100.00", "-100.00"),
            ("Salary", "1950.00", "2000.00", "-50.00"),
            ("Broker", "10.00", "0.00", "10.00"),
            ("Groceries", "35.00", "30.00", "5.00"),
        ],
        spending=("55.00", "150.00", "-95.00"),
    ),
]


@dataclass(frozen=True)
class PaceCase:
    id: str
    month: date
    checked: date
    today: date
    money: list[Money]
    days: int
    ends: list[tuple[str, str, str]]
    """The last of the days: the day, spent since the 1st, and usual."""


# How spending ran from the 1st on: every day is what was spent up to it.
PACE_CASES: list[PaceCase] = [
    PaceCase(
        # Up to the 2nd, two months of three had spent 30. Of each day alone
        # the median is nothing. A refund takes the line back down, and what
        # is past the day the data goes through is not there yet.
        id="it_ends_where_the_data_goes_beside_the_median_up_to_each_day",
        month=date(2026, 4, 1),
        checked=date(2026, 4, 3),
        today=date(2026, 4, 9),
        money=[
            on("01-01", "-30.00"),
            on("02-02", "-30.00"),
            on("03-03", "-30.00"),
            on("04-01", "-5.00"),
            on("04-01", "2000.00", "Salary"),
            on("04-01", "-70.00", "Broker"),
            on("04-02", "2.00"),
            on("04-02", "-9.00", None),
            on("04-03", "-7.00", "Cinema"),
            on("04-04", "-40.00"),
        ],
        days=3,
        ends=[
            ("04-01", "5.00", "0.00"),
            ("04-02", "3.00", "30.00"),
            ("04-03", "10.00", "30.00"),
        ],
    ),
    PaceCase(
        id="a_shorter_month_stays_at_its_end",
        month=_MARCH,
        checked=date(2026, 3, 30),
        today=_WHOLE_MARCH,
        money=[
            on("02-27", "-1.00"),
            on("02-28", "-20.00"),
            on("03-01", "-5.00"),
            on("03-30", "-50.00"),
        ],
        days=30,
        ends=[
            ("03-27", "5.00", "1.00"),
            ("03-28", "5.00", "21.00"),
            ("03-29", "5.00", "21.00"),
            ("03-30", "55.00", "21.00"),
        ],
    ),
    PaceCase(
        # The last of its days has the rest of a longer month, as the
        # comparison of the two has.
        id="a_month_that_is_over_ends_on_the_whole_of_the_others",
        month=date(2026, 2, 9),
        checked=date(2026, 3, 3),
        today=date(2026, 3, 5),
        money=[
            on("01-28", "-3.00"),
            on("01-31", "-20.00"),
            on("02-28", "-50.00"),
        ],
        days=28,
        ends=[("02-27", "0.00", "0.00"), ("02-28", "50.00", "23.00")],
    ),
    PaceCase(
        id="with_nothing_to_compare_to_there_is_none",
        month=date(2026, 1, 1),
        checked=date(2026, 1, 20),
        today=date(2026, 1, 20),
        money=[on("01-02", "-10.00")],
        days=0,
        ends=[],
    ),
]
