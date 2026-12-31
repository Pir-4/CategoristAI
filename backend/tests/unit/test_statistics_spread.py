"""What a Spread Payment is divided into, and what of it counts. Pure
arithmetic: no database, no mocks and no clock.

The cases are in `tests/test_data/statistics_spread_cases.py`.
"""

from collections import defaultdict
from datetime import date
from decimal import Decimal

import pytest

from app.services.statistics_calculator import read_period
from app.services.statistics_periods import year_of
from app.services.statistics_spread import day_parts
from tests.test_data.statistics_cases import TODAY, shown
from tests.test_data.statistics_spread_cases import (
    PARTS_CASES,
    SPREAD_CASES,
    PartsCase,
    SpreadCase,
)


@pytest.mark.parametrize(
    "case", PARTS_CASES, ids=[case.id for case in PARTS_CASES]
)
def test_the_parts_add_up_to_the_payment(case: PartsCase):
    parts = day_parts(Decimal(case.amount), case.spread)

    months: defaultdict[str, Decimal] = defaultdict(Decimal)
    for day, amount in parts:
        months[f"{day:%Y-%m}"] += amount
    assert months == {
        month: Decimal(amount) for month, amount in case.months.items()
    }
    by_day = dict(parts)
    # A day has one part, and a month has one for each of its days.
    assert len(by_day) == len(parts)
    assert {day: by_day[date.fromisoformat(day)] for day in case.days} == {
        day: Decimal(amount) for day, amount in case.days.items()
    }


@pytest.mark.parametrize(
    "case", SPREAD_CASES, ids=[case.id for case in SPREAD_CASES]
)
def test_what_counts_of_the_parts(case: SpreadCase):
    page = read_period(
        [case.payment], shown(case.account), year_of(TODAY), TODAY
    )

    expected = [
        None if figure is None else Decimal(figure) for figure in case.months
    ] + [None] * 7
    assert list(page.spending.line.figures) == expected
