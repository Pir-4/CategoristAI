"""A year by months, a month by weeks, a week by days, and how far the page can
be paged. Pure: no database and no clock.

The cases are in `tests/test_data/period_cases.py`.
"""

from datetime import date
from decimal import Decimal

import pytest

from app.models import Account
from app.services.statistics_calculator import read_period, read_reach
from app.services.statistics_periods import month_of, period_of, year_of
from tests.test_data.period_cases import (
    COLUMNS_CASES,
    PAGING_CASES,
    ColumnsCase,
    PagingCase,
)
from tests.test_data.statistics_cases import MAIN, TODAY, money, shown


@pytest.mark.parametrize(
    "case", COLUMNS_CASES, ids=[case.id for case in COLUMNS_CASES]
)
def test_columns(case: ColumnsCase):
    period = period_of(case.scale, case.day)

    assert [(each.first, each.last) for each in period.columns] == case.columns


@pytest.mark.parametrize(
    "case", PAGING_CASES, ids=[case.id for case in PAGING_CASES]
)
def test_paging(case: PagingCase):
    reach = read_reach(case.accounts, case.money, TODAY)

    period = reach.period(case.scale, case.day)

    assert period.first == case.first
    assert reach.before(period) == case.previous
    assert reach.after(period) == case.next


def test_the_weeks_of_a_month_add_up_to_it_in_the_year():
    # Filed from Tuesday 3 March; each amount is another power of two.
    account = Account(id=MAIN.id, filing_start=date(2026, 3, 3))
    pieces = [
        money("-1.00", day=date(2026, 3, 3)),
        money("-2.00", day=date(2026, 3, 8)),
        money("-4.00", day=date(2026, 3, 9)),
        money("-8.00", day=date(2026, 3, 31)),
        money("-16.00", day=date(2026, 4, 1)),
    ]

    march = read_period(
        pieces, shown(account), month_of(date(2026, 3, 1)), TODAY
    ).spending.line
    year = read_period(
        pieces, shown(account), year_of(TODAY), TODAY
    ).spending.line

    # The week of Sunday 1 March was over before the filing began.
    assert march.figures == (
        None,
        *map(Decimal, ("3.00", "4.00", "0.00", "0.00", "8.00")),
    )
    assert march.total == year.figures[2] == Decimal("15.00")
