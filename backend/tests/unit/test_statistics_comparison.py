"""What a month is compared to, and what differs. Pure arithmetic: no
database, no mocks and no clock.

The cases are in `tests/test_data/statistics_comparison_cases.py`.
"""

import pytest

from app.services.statistics_comparison import (
    Difference,
    compare_month,
    read_data_through,
)
from app.services.statistics_periods import Span
from tests.test_data.statistics_cases import shown
from tests.test_data.statistics_comparison_cases import (
    COMPARISON_CASES,
    DATA_THROUGH_CASES,
    EVERYDAY,
    FULL_MONTHS_CASES,
    PACE_CASES,
    Checked,
    ComparisonCase,
    DataThroughCase,
    FullMonthsCase,
    PaceCase,
)


def _by_id(checked: Checked) -> dict:
    return {account.id: day for account, day in checked.items()}


def _names(months: tuple[Span, ...]) -> list[str]:
    return [f"{month.first:%Y-%m}" for month in months]


def _written(difference: Difference) -> tuple[str, str, str]:
    """As the API writes them, so that "-0.00" and a third decimal show."""
    return (
        str(difference.amount),
        str(difference.usual),
        str(difference.difference),
    )


@pytest.mark.parametrize(
    "case", DATA_THROUGH_CASES, ids=[case.id for case in DATA_THROUGH_CASES]
)
def test_how_far_the_data_goes(case: DataThroughCase):
    through = read_data_through(case.accounts, _by_id(case.checked))

    assert through.day == case.day
    assert [account.name for account in through.behind] == case.behind


@pytest.mark.parametrize(
    "case", FULL_MONTHS_CASES, ids=[case.id for case in FULL_MONTHS_CASES]
)
def test_which_months_are_full(case: FullMonthsCase):
    comparison = compare_month(
        case.money,
        shown(*case.accounts),
        case.today,
        case.today,
        _by_id(case.checked),
    )

    assert _names(comparison.full_months) == case.full
    assert [
        (
            f"{each.month.first:%Y-%m}",
            each.reason,
            [a.name for a in each.accounts],
        )
        for each in comparison.left_out
    ] == case.left_out


@pytest.mark.parametrize(
    "case", COMPARISON_CASES, ids=[case.id for case in COMPARISON_CASES]
)
def test_what_differs(case: ComparisonCase):
    comparison = compare_month(
        case.money,
        shown(*case.accounts),
        case.month,
        case.today,
        {EVERYDAY.id: case.checked},
    )

    assert comparison.compared_to is case.compared_to
    assert comparison.waits_for_data is case.waits_for_data
    assert _names(comparison.compared_with) == case.months
    assert comparison.through == case.through
    assert [
        (each.category.name, *_written(each.difference))
        for each in comparison.changes
    ] == case.changes
    assert (
        comparison.spending and _written(comparison.spending)
    ) == case.spending


@pytest.mark.parametrize(
    "case", PACE_CASES, ids=[case.id for case in PACE_CASES]
)
def test_how_the_month_is_going(case: PaceCase):
    pace = compare_month(
        case.money,
        shown(EVERYDAY),
        case.month,
        case.today,
        {EVERYDAY.id: case.checked},
    ).pace

    assert len(pace) == case.days
    assert [
        (f"{each.day:%m-%d}", str(each.spent), str(each.usual))
        for each in pace[len(pace) - len(case.ends) :]
    ] == case.ends
