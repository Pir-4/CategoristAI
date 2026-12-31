"""What the figures of the Statistics page say. Pure arithmetic: no database,
no mocks and no clock.

The cases are in `tests/test_data/statistics_cases.py`.
"""

from datetime import date
from decimal import Decimal

import pytest

from app.services.statistics_calculator import read_period
from app.services.statistics_periods import week_of, year_of
from tests.test_data.statistics_cases import (
    DATA_END_CASES,
    EMPTY_CASES,
    TODAY,
    TOTALS_CASES,
    DataEndCase,
    EmptyCase,
    TotalsCase,
    money,
    shown,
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


@pytest.mark.parametrize(
    "case", DATA_END_CASES, ids=[case.id for case in DATA_END_CASES]
)
def test_a_day_no_statement_reaches_is_empty_unless_it_has_money(
    case: DataEndCase,
):
    page = read_period(
        case.money, shown(), week_of(TODAY), TODAY, data_through=case.through
    )

    lines = {
        row.category.name: row.line
        for group in page.spending.groups
        for row in group.categories
    } | {"": page.spending.line}
    assert {
        name: [
            None if each is None else str(each) for each in lines[name].figures
        ]
        for name in case.spending
    } == {name: [*week, *[None] * 4] for name, week in case.spending.items()}
    assert [column.has_data for column in page.columns] == [
        *case.has_data,
        *[False] * 4,
    ]


def test_what_is_left_needs_both_income_and_spending_to_be_known():
    """Of a week no statement reaches, with only a part of the money there."""

    def left(*pieces) -> Decimal | None:
        week = week_of(TODAY)
        return read_period(
            pieces, shown(), week, TODAY, data_through=date(2026, 5, 14)
        ).what_is_left.net_income

    spent = money("-5.00", day=TODAY)
    assert left(spent) is None
    assert left(spent, money("9.00", "Salary", day=TODAY)) == Decimal("4.00")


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
