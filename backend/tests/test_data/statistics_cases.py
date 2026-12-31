"""Statistics cases - the single source of truth for what the figures say.

One small household for all of them: two groups of Categories, one Category in
none, and an income and a savings one. A case names the money that counts and
the rows it expects. Expected values are worked out by hand from the amounts,
never copied from the code.

Amounts are written as the bank signs them: money that left is negative.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from uuid import UUID, uuid4

from app.core import CategoryKind
from app.models import Account, Category, CategoryGroup, Spread
from app.services.statistics_calculator import Money, Shown

TODAY = date(2026, 5, 20)

HOME = CategoryGroup(id=uuid4(), name="Home")
FUN = CategoryGroup(id=uuid4(), name="Fun")
EMPTY = CategoryGroup(id=uuid4(), name="Empty")


def _category(
    name: str,
    group: CategoryGroup | None = None,
    kind: CategoryKind = CategoryKind.SPENDING,
    is_active: bool = True,
) -> Category:
    return Category(
        id=uuid4(),
        name=name,
        group_id=group and group.id,
        kind=kind,
        is_active=is_active,
    )


# As the owner's list gives them: in order within a group, mixed between them.
CATEGORIES = [
    _category("Cinema", FUN),
    _category("Rent", HOME),
    _category("Groceries", HOME),
    _category("Gifts"),
    _category("Old hobby", FUN, is_active=False),
    _category("Salary", HOME, CategoryKind.INCOME),
    _category("Broker", kind=CategoryKind.SAVINGS),
]
_HIDDEN = _category("Hidden")
"""Switched off: money of it is there, and `shown` does not have it."""
_BY_NAME = {category.name: category for category in (*CATEGORIES, _HIDDEN)}

MAIN = Account(id=uuid4(), filing_start=date(2026, 3, 15))


def shown(*accounts: Account) -> Shown:
    return Shown(
        accounts=accounts or (MAIN,),
        categories=CATEGORIES,
        groups=[HOME, FUN, EMPTY],
    )


def money(
    amount: str,
    category: str | None = "Groceries",
    *,
    day: date = date(2026, 4, 10),
    account_id: UUID = MAIN.id,
    spread: Spread | None = None,
) -> Money:
    """`category` None: not filed. `spread`: to be read by its parts."""
    return Money(
        day=day,
        amount=Decimal(amount),
        account_id=account_id,
        category_id=_BY_NAME[category].id if category else None,
        transaction_id=uuid4(),
        spread=spread,
    )


@dataclass(frozen=True)
class TotalsCase:
    id: str
    money: list[Money]
    rows: dict[str, str] = field(default_factory=dict)
    """The year of each Category and group named; the rest are 0.00."""
    spending: str = "0.00"
    money_in: str = "0.00"
    money_out: str = "0.00"


# What a piece of money adds to: its Category, its group and the total, or, not
# filed, neither of them.
TOTALS_CASES: list[TotalsCase] = [
    TotalsCase(
        id="spending_adds_up_by_category_by_group_and_in_all",
        money=[
            money("-10.00", "Groceries"),
            money("-5.50", "Groceries", day=date(2026, 5, 2)),
            money("-100.00", "Rent"),
            money("-7.00", "Cinema"),
            money("-1.00", "Gifts"),
        ],
        rows={
            "Groceries": "15.50",
            "Rent": "100.00",
            "Home": "115.50",
            "Cinema": "7.00",
            "Fun": "7.00",
            "Gifts": "1.00",
            "": "1.00",
        },
        spending="123.50",
    ),
    TotalsCase(
        id="a_refund_larger_than_the_purchases_is_below_zero",
        money=[money("-10.00"), money("30.00"), money("-100.00", "Rent")],
        rows={"Groceries": "-20.00", "Rent": "100.00", "Home": "80.00"},
        spending="80.00",
    ),
    TotalsCase(
        # Salary is under Home, where the owner put it.
        id="income_and_savings_do_not_reach_spending",
        money=[
            money("2000.00", "Salary"),
            money("-300.00", "Broker"),
            money("-10.00"),
        ],
        rows={"Groceries": "10.00", "Home": "10.00"},
        spending="10.00",
    ),
    TotalsCase(
        id="money_not_filed_is_in_and_out_apart_and_in_no_total",
        money=[money("-40.00", None), money("15.00", None), money("-10.00")],
        rows={"Groceries": "10.00", "Home": "10.00"},
        spending="10.00",
        money_in="15.00",
        money_out="40.00",
    ),
]


@dataclass(frozen=True)
class EmptyCase:
    id: str
    accounts: list[Account]
    money: list[Money]
    months: list[str | None]
    """Spending from January on; the months left out of the list have none."""


_LATER = Account(id=uuid4(), filing_start=date(2026, 4, 1))
_NO_START = Account(id=uuid4(), filing_start=None)
_NOTHING_FILEABLE = Account(id=uuid4(), filing_start=None)

# Empty is not zero: a month has a figure from the day the owner files from to
# today (TODAY is in May), and "0.00" only when nothing was spent in it.
EMPTY_CASES: list[EmptyCase] = [
    EmptyCase(
        id="from_the_month_of_the_filing_start_to_the_current_one",
        accounts=[MAIN],
        money=[money("-10.00")],
        months=[None, None, "0.00", "10.00", "0.00"],
    ),
    EmptyCase(
        id="the_earliest_filing_start_opens_the_page",
        accounts=[_LATER, MAIN],
        money=[money("-10.00")],
        months=[None, None, "0.00", "10.00", "0.00"],
    ),
    EmptyCase(
        # Without a Filing Start an Account is filed from its first money; one
        # that never had any, such as a vault, opens nothing.
        id="without_a_filing_start_the_first_money_opens_the_page",
        accounts=[_NOTHING_FILEABLE, _NO_START],
        money=[
            money("-3.00", day=date(2026, 2, 28), account_id=_NO_START.id),
        ],
        months=[None, "3.00", "0.00", "0.00", "0.00"],
    ),
    EmptyCase(
        # A date the owner typed can be ahead: it counts when it comes.
        id="money_of_a_day_to_come_does_not_count_yet",
        accounts=[MAIN],
        money=[
            money("-1.00", day=TODAY),
            money("-2.00", day=date(2026, 5, 21)),
            money("-4.00", day=date(2026, 6, 1)),
        ],
        months=[None, None, "0.00", "0.00", "1.00"],
    ),
    EmptyCase(
        id="an_account_that_is_not_shown_counts_nowhere",
        accounts=[MAIN],
        money=[
            money("-8.00", day=date(2026, 4, 1), account_id=_NO_START.id),
            money("-10.00"),
        ],
        months=[None, None, "0.00", "10.00", "0.00"],
    ),
    EmptyCase(
        id="another_year_is_not_in_this_one",
        accounts=[_NO_START],
        money=[
            money("-9.00", day=date(2025, 12, 31), account_id=_NO_START.id),
            money("-1.00", day=date(2026, 1, 1), account_id=_NO_START.id),
        ],
        months=["1.00", "0.00", "0.00", "0.00", "0.00"],
    ),
]


@dataclass(frozen=True)
class DataEndCase:
    id: str
    money: list[Money]
    spending: dict[str, list[str | None]]
    """The week of TODAY, Monday 18 to Wednesday 20 May, by row; "" is all of
    it. The days after TODAY have none."""
    has_data: list[bool]
    through: date | None = date(2026, 5, 18)
    """The last day all the Accounts have data for."""


_TUESDAY = date(2026, 5, 19)

# Past the statements a zero would say that nothing was spent, when it is not
# known. Money that is there all the same is shown: the total has it.
DATA_END_CASES: list[DataEndCase] = [
    DataEndCase(
        id="the_days_after_the_last_statement_are_empty",
        money=[money("-3.00", day=date(2026, 5, 18))],
        spending={
            "Groceries": ["3.00", None, None],
            "Rent": ["0.00", None, None],
            "": ["3.00", None, None],
        },
        has_data=[True, False, False],
    ),
    DataEndCase(
        # Such as that of an Account whose statements go further, a pending
        # payment, or a part of a rent paid before.
        id="money_after_it_is_shown_and_what_has_none_stays_empty",
        money=[money("-5.00", "Rent", day=_TUESDAY)],
        spending={
            "Groceries": ["0.00", None, None],
            "Rent": ["0.00", "5.00", None],
            "": ["0.00", "5.00", None],
        },
        has_data=[True, True, False],
    ),
    DataEndCase(
        # Bought and given back: 0.00 is known here.
        id="money_that_comes_to_nothing_is_a_zero",
        money=[money("-5.00", day=_TUESDAY), money("5.00", day=_TUESDAY)],
        spending={
            "Groceries": ["0.00", "0.00", None],
            "Rent": ["0.00", None, None],
            "": ["0.00", "0.00", None],
        },
        has_data=[True, True, False],
    ),
    DataEndCase(
        id="money_of_a_category_that_is_switched_off_opens_no_day",
        money=[money("-5.00", "Hidden", day=_TUESDAY)],
        spending={"": ["0.00", None, None]},
        has_data=[True, False, False],
    ),
    DataEndCase(
        id="while_it_is_not_known_where_the_data_ends_no_day_is_emptied",
        money=[],
        spending={"": ["0.00", "0.00", "0.00"]},
        has_data=[True, True, True],
        through=None,
    ),
]
