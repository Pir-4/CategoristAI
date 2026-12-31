"""What the figures of the Statistics page say. Pure arithmetic: no database,
no mocks and no clock.

The cases are in `tests/test_data/statistics_cases.py`.
"""

from datetime import date
from decimal import Decimal

import pytest

from app.services.statistics_calculator import read_period
from app.services.statistics_periods import year_of
from tests.test_data.statistics_cases import (
    EMPTY_CASES,
    TODAY,
    TOTALS_CASES,
    EmptyCase,
    TotalsCase,
    money,
    shown,
)


def test_a_year_is_its_twelve_months():
    year = year_of(date(2028, 2, 29))

    assert (year.first, year.last) == (date(2028, 1, 1), date(2028, 12, 31))
    assert len(year.columns) == 12
    february = year.columns[1]
    assert (february.first, february.last) == (
        date(2028, 2, 1),
        date(2028, 2, 29),
    )


@pytest.mark.parametrize(
    "case", TOTALS_CASES, ids=[case.id for case in TOTALS_CASES]
)
def test_totals(case: TotalsCase):
    page = read_period(case.money, shown(), year_of(TODAY), TODAY)

    rows = {}
    for group in page.spending.groups:
        rows[group.group.name if group.group else ""] = group.line.total
        for row in group.categories:
            rows[row.category.name] = row.line.total
    # "Old hobby" is archived and has no money here.
    everything = ["Home", "Rent", "Groceries", "Fun", "Cinema", "", "Gifts"]
    assert rows == {
        name: Decimal(case.rows.get(name, "0.00")) for name in everything
    }
    # The owner's order: groups as they put them, no group last.
    assert list(rows) == everything
    assert page.spending.line.total == Decimal(case.spending)
    assert page.not_filed.money_in.total == Decimal(case.money_in)
    assert page.not_filed.money_out.total == Decimal(case.money_out)


@pytest.mark.parametrize(
    "case", EMPTY_CASES, ids=[case.id for case in EMPTY_CASES]
)
def test_a_month_without_data_is_empty_and_not_zero(case: EmptyCase):
    page = read_period(case.money, shown(*case.accounts), year_of(TODAY), TODAY)

    expected = [
        None if figure is None else Decimal(figure) for figure in case.months
    ] + [None] * 7
    assert list(page.spending.line.figures) == expected
    assert [column.has_data for column in page.columns] == [
        figure is not None for figure in expected
    ]


def test_an_archived_category_is_listed_only_where_it_has_money():
    def listed(pieces) -> bool:
        page = read_period(pieces, shown(), year_of(TODAY), TODAY)
        return "Old hobby" in [
            row.category.name
            for group in page.spending.groups
            for row in group.categories
        ]

    # Bought and given back in full: 0.00, and still money it had.
    assert listed([money("-5.00", "Old hobby"), money("5.00", "Old hobby")])
    assert not listed([money("-5.00", "Old hobby", day=date(2025, 6, 1))])
