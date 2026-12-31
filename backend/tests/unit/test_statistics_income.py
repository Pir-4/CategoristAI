"""What was earned and what is left of it. Pure arithmetic: no database, no
mocks and no clock.

The cases are in `tests/test_data/statistics_income_cases.py`.
"""

from datetime import date
from decimal import Decimal

import pytest

from app.services.statistics_calculator import read_period
from app.services.statistics_periods import Period, Span, year_of
from tests.test_data.statistics_cases import TODAY, money, shown
from tests.test_data.statistics_income_cases import (
    INTEREST_CASES,
    LEFT_CASES,
    InterestCase,
    LeftCase,
)


def _decimal(figure: str | None) -> Decimal | None:
    return None if figure is None else Decimal(figure)


@pytest.mark.parametrize(
    "case", LEFT_CASES, ids=[case.id for case in LEFT_CASES]
)
def test_what_is_left(case: LeftCase):
    page = read_period(case.money, shown(), year_of(TODAY), TODAY)

    assert page.income.line.total == Decimal(case.income)
    assert page.spending.line.total == Decimal(case.spending)
    assert page.savings.line.total == Decimal(case.savings)
    left = page.what_is_left
    assert left.net_income == Decimal(case.net_income)
    assert left.savings_rate == _decimal(case.rate)
    assert left.from_earlier_money == _decimal(case.from_earlier)
    assert left.provisional is case.provisional


@pytest.mark.parametrize(
    "case", INTEREST_CASES, ids=[case.id for case in INTEREST_CASES]
)
def test_interest_counts_from_the_day_its_account_does(case: InterestCase):
    page = read_period(
        case.money,
        shown(*case.accounts),
        year_of(TODAY),
        TODAY,
        filed_from=case.filed_from,
    )

    expected = [_decimal(figure) for figure in case.months] + [None] * 7
    assert list(page.interest.figures) == expected
    # No Category here has earned anything: it is all of the income.
    assert page.income.line == page.interest


def test_a_week_has_no_savings_rate():
    """The salary is in one week of four: its rate would say nothing."""
    pieces = [money("100.00", "Salary"), money("-10.00")]

    def rate(*columns: Span) -> Decimal | None:
        page = read_period(pieces, shown(), Period(columns=columns), TODAY)
        assert page.what_is_left.net_income == Decimal("90.00")
        return page.what_is_left.savings_rate

    # Monday to Sunday, around the money's day; then a month.
    assert rate(Span(date(2026, 4, 6), date(2026, 4, 12))) is None
    assert rate(Span(date(2026, 4, 1), date(2026, 4, 30))) == Decimal("0.9")


def test_a_period_without_data_has_nothing_left_to_tell():
    left = read_period(
        [], shown(), year_of(date(2025, 1, 1)), TODAY
    ).what_is_left

    assert left.net_income is None
    assert left.savings_rate is None
    assert left.from_earlier_money is None
    assert left.provisional is False
