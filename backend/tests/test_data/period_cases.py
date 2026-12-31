"""Period cases - the columns of a year, a month and a week, and how far the
page can be paged.

Every day is written out from a calendar, never worked out by the code: 1 March
2026 is a Sunday, 1 June 2026 a Monday and 1 January 2026 a Thursday.
"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid4

from app.core import Scale
from app.models import Account, Spread
from app.services.statistics_calculator import Money
from tests.test_data.statistics_cases import money
from tests.test_data.statistics_income_cases import interest


@dataclass(frozen=True)
class ColumnsCase:
    id: str
    scale: Scale
    day: date
    columns: list[tuple[date, date]]


def _each(*days: date) -> list[tuple[date, date]]:
    return [(day, day) for day in days]


COLUMNS_CASES: list[ColumnsCase] = [
    ColumnsCase(
        # A leap one.
        id="a_year_is_its_twelve_months",
        scale=Scale.YEAR,
        day=date(2028, 2, 29),
        columns=[
            (date(2028, 1, 1), date(2028, 1, 31)),
            (date(2028, 2, 1), date(2028, 2, 29)),
            (date(2028, 3, 1), date(2028, 3, 31)),
            (date(2028, 4, 1), date(2028, 4, 30)),
            (date(2028, 5, 1), date(2028, 5, 31)),
            (date(2028, 6, 1), date(2028, 6, 30)),
            (date(2028, 7, 1), date(2028, 7, 31)),
            (date(2028, 8, 1), date(2028, 8, 31)),
            (date(2028, 9, 1), date(2028, 9, 30)),
            (date(2028, 10, 1), date(2028, 10, 31)),
            (date(2028, 11, 1), date(2028, 11, 30)),
            (date(2028, 12, 1), date(2028, 12, 31)),
        ],
    ),
    ColumnsCase(
        # Begins with one day of a week and ends with two of another.
        id="the_weeks_of_a_month_are_cut_at_its_edges",
        scale=Scale.MONTH,
        day=date(2026, 3, 17),
        columns=[
            (date(2026, 3, 1), date(2026, 3, 1)),
            (date(2026, 3, 2), date(2026, 3, 8)),
            (date(2026, 3, 9), date(2026, 3, 15)),
            (date(2026, 3, 16), date(2026, 3, 22)),
            (date(2026, 3, 23), date(2026, 3, 29)),
            (date(2026, 3, 30), date(2026, 3, 31)),
        ],
    ),
    ColumnsCase(
        id="a_month_from_a_monday_begins_with_a_whole_week",
        scale=Scale.MONTH,
        day=date(2026, 6, 30),
        columns=[
            (date(2026, 6, 1), date(2026, 6, 7)),
            (date(2026, 6, 8), date(2026, 6, 14)),
            (date(2026, 6, 15), date(2026, 6, 21)),
            (date(2026, 6, 22), date(2026, 6, 28)),
            (date(2026, 6, 29), date(2026, 6, 30)),
        ],
    ),
    ColumnsCase(
        id="a_week_across_two_years_is_whole",
        scale=Scale.WEEK,
        day=date(2026, 1, 1),
        columns=_each(
            date(2025, 12, 29),
            date(2025, 12, 30),
            date(2025, 12, 31),
            date(2026, 1, 1),
            date(2026, 1, 2),
            date(2026, 1, 3),
            date(2026, 1, 4),
        ),
    ),
    ColumnsCase(
        id="a_sunday_ends_its_week",
        scale=Scale.WEEK,
        day=date(2026, 3, 1),
        columns=_each(
            date(2026, 2, 23),
            date(2026, 2, 24),
            date(2026, 2, 25),
            date(2026, 2, 26),
            date(2026, 2, 27),
            date(2026, 2, 28),
            date(2026, 3, 1),
        ),
    ),
]


@dataclass(frozen=True)
class PagingCase:
    """On `statistics_cases.TODAY`, Wednesday 20 May 2026."""

    id: str
    scale: Scale
    day: date | None
    first: date
    """The first day of the period that is shown."""
    previous: date | None
    next: date | None
    starts: tuple[date | None, ...] = (date(2026, 3, 17),)
    """The Filing Start of each Account."""
    money: tuple[Money, ...] = ()

    @property
    def accounts(self) -> list[Account]:
        return [Account(id=uuid4(), filing_start=each) for each in self.starts]


def _spent(*days: date, account_id: UUID | None = None) -> tuple[Money, ...]:
    return tuple(
        money("-1.00", day=day, account_id=account_id or uuid4())
        for day in days
    )


# The pages go from the period of the earliest Filing Start to the current one.
PAGING_CASES: list[PagingCase] = [
    PagingCase(
        id="without_a_day_the_current_period_and_nothing_after_it",
        scale=Scale.WEEK,
        day=None,
        first=date(2026, 5, 18),
        previous=date(2026, 5, 11),
        next=None,
    ),
    PagingCase(
        id="between_the_ends_both_ways",
        scale=Scale.MONTH,
        day=date(2026, 4, 30),
        first=date(2026, 4, 1),
        # Where the owner files from, not the 1st: a week opened from there
        # is one that has something in it.
        previous=date(2026, 3, 17),
        next=date(2026, 5, 1),
    ),
    PagingCase(
        id="nothing_before_the_period_of_the_filing_start",
        scale=Scale.MONTH,
        day=date(2026, 3, 31),
        first=date(2026, 3, 1),
        previous=None,
        next=date(2026, 4, 1),
    ),
    PagingCase(
        id="a_year_leads_to_the_next_until_the_current_one",
        scale=Scale.YEAR,
        day=date(2025, 12, 31),
        starts=(date(2025, 11, 5),),
        first=date(2025, 1, 1),
        previous=None,
        next=date(2026, 1, 1),
    ),
    PagingCase(
        # Such as a vault: its first row must not take the pages back.
        id="the_earliest_filing_start_whatever_an_account_without_one_has",
        scale=Scale.MONTH,
        day=date(2026, 3, 1),
        starts=(date(2026, 4, 1), date(2026, 3, 17), None),
        money=_spent(date(2025, 8, 3)),
        first=date(2026, 3, 1),
        previous=None,
        next=date(2026, 4, 1),
    ),
    PagingCase(
        id="without_any_filing_start_the_first_money",
        scale=Scale.MONTH,
        day=date(2026, 4, 1),
        starts=(None, None),
        money=_spent(date(2026, 5, 2), date(2026, 3, 9)),
        first=date(2026, 4, 1),
        previous=date(2026, 3, 9),
        next=date(2026, 5, 1),
    ),
    PagingCase(
        # One paid in May for the months from April, and one still to be paid
        # for those from January, which has no parts yet.
        id="without_any_filing_start_the_first_part_of_a_payment",
        scale=Scale.WEEK,
        day=date(2026, 4, 8),
        starts=(None,),
        money=(
            money(
                "-9.00",
                day=date(2026, 5, 2),
                spread=Spread(3, date(2026, 4, 1)),
            ),
            money(
                "-9.00",
                day=date(2026, 5, 21),
                spread=Spread(3, date(2026, 1, 1)),
            ),
        ),
        first=date(2026, 4, 6),
        previous=date(2026, 4, 1),
        next=date(2026, 4, 13),
    ),
    PagingCase(
        # Interest is never filed: there is nothing to do on its pages.
        id="without_any_filing_start_older_interest_leads_nowhere",
        scale=Scale.MONTH,
        day=date(2026, 5, 1),
        starts=(None, None),
        money=(
            interest("1.00", day=date(2025, 8, 3), account_id=uuid4()),
            *_spent(date(2026, 5, 2)),
        ),
        first=date(2026, 5, 1),
        previous=None,
        next=None,
    ),
    PagingCase(
        id="a_filing_start_ahead_leaves_the_current_period_alone",
        scale=Scale.MONTH,
        day=None,
        starts=(date(2026, 7, 1),),
        first=date(2026, 5, 1),
        previous=None,
        next=None,
    ),
    PagingCase(
        # The last week a date can be in has no Sunday.
        id="a_day_to_come_is_the_current_period",
        scale=Scale.WEEK,
        day=date.max,
        first=date(2026, 5, 18),
        previous=date(2026, 5, 11),
        next=None,
    ),
]
