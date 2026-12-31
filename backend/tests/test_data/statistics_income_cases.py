"""What was earned, and what is left of it: the cases.

The household, its Categories and the day are those of `statistics_cases`:
Groceries is spending, Salary income, Broker savings. Expected values are
worked out by hand from the amounts, never copied from the code.
"""

from dataclasses import dataclass, replace
from datetime import date
from uuid import UUID, uuid4

from app.models import Account
from app.services.statistics_calculator import Money
from tests.test_data.statistics_cases import MAIN, money


def interest(
    amount: str,
    *,
    day: date = date(2026, 4, 10),
    account_id: UUID = MAIN.id,
) -> Money:
    piece = money(amount, None, day=day, account_id=account_id)
    return replace(piece, is_interest=True)


@dataclass(frozen=True)
class LeftCase:
    id: str
    money: list[Money]
    income: str = "0.00"
    spending: str = "0.00"
    savings: str = "0.00"
    net_income: str = "0.00"
    rate: str | None = None
    from_earlier: str | None = None
    provisional: bool = False


LEFT_CASES: list[LeftCase] = [
    # What is income, and what is left of it.
    LeftCase(
        id="net_income_is_income_less_spending_whatever_was_put_aside",
        money=[
            money("2000.00", "Salary"),
            money("-500.00", "Groceries"),
            money("-300.00", "Broker"),
        ],
        income="2000.00",
        spending="500.00",
        savings="300.00",
        net_income="1500.00",
        rate="0.750",
    ),
    LeftCase(
        id="money_taken_back_from_savings_is_not_income",
        money=[
            money("1000.00", "Salary"),
            money("-1000.00", "Broker"),
            money("300.00", "Broker"),
        ],
        income="1000.00",
        savings="700.00",
        net_income="1000.00",
        rate="1.000",
    ),
    LeftCase(
        id="interest_is_income_and_is_not_left_to_file",
        money=[interest("4.00"), money("-1.00")],
        income="4.00",
        spending="1.00",
        net_income="3.00",
        rate="0.750",
    ),
    # The Savings Rate: a share of income, so nothing without any.
    LeftCase(
        id="without_income_there_is_no_rate",
        money=[money("-10.00")],
        spending="10.00",
        net_income="-10.00",
    ),
    LeftCase(
        id="income_given_back_is_no_income_to_take_a_share_of",
        money=[money("-100.00", "Salary"), money("-10.00")],
        income="-100.00",
        spending="10.00",
        net_income="-110.00",
    ),
    LeftCase(
        id="spending_above_income_is_below_zero",
        money=[money("100.00", "Salary"), money("-150.00")],
        income="100.00",
        spending="150.00",
        net_income="-50.00",
        rate="-0.500",
    ),
    LeftCase(
        # 1 / 3.
        id="the_rate_is_rounded",
        money=[money("3.00", "Salary"), money("-2.00")],
        income="3.00",
        spending="2.00",
        net_income="1.00",
        rate="0.333",
    ),
    # Putting aside more than was left takes the rest from earlier money.
    LeftCase(
        id="more_put_aside_than_was_left_came_from_earlier_money",
        money=[
            money("1000.00", "Salary"),
            money("-600.00"),
            money("-900.00", "Broker"),
        ],
        income="1000.00",
        spending="600.00",
        savings="900.00",
        net_income="400.00",
        rate="0.400",
        from_earlier="500.00",
    ),
    LeftCase(
        # Not 150.00: the other 50.00 was overspent, not put aside.
        id="with_nothing_left_all_that_was_put_aside_came_from_earlier_money",
        money=[
            money("100.00", "Salary"),
            money("-150.00"),
            money("-100.00", "Broker"),
        ],
        income="100.00",
        spending="150.00",
        savings="100.00",
        net_income="-50.00",
        rate="-0.500",
        from_earlier="100.00",
    ),
    LeftCase(
        id="taking_out_of_savings_puts_nothing_aside",
        money=[money("-150.00"), money("20.00", "Broker")],
        spending="150.00",
        savings="-20.00",
        net_income="-150.00",
    ),
    # Provisional while anything is not filed, in either direction.
    LeftCase(
        id="money_in_not_filed_makes_the_totals_provisional",
        money=[money("-10.00"), money("5.00", None)],
        spending="10.00",
        net_income="-10.00",
        provisional=True,
    ),
    LeftCase(
        id="money_out_not_filed_makes_the_totals_provisional",
        money=[money("-10.00"), money("-5.00", None)],
        spending="10.00",
        net_income="-10.00",
        provisional=True,
    ),
    LeftCase(
        id="money_not_filed_in_another_year_does_not",
        money=[money("-10.00"), money("-5.00", None, day=date(2025, 6, 1))],
        spending="10.00",
        net_income="-10.00",
    ),
]


@dataclass(frozen=True)
class InterestCase:
    id: str
    accounts: list[Account]
    money: list[Money]
    months: list[str | None]
    """The interest from January on; the months left out have none."""
    filed_from: date | None = None


_NO_START = Account(id=uuid4(), filing_start=None)
_VAULT = Account(id=uuid4(), filing_start=None)

# Interest is never filed, so it says nothing of when its Account is filed
# from: it opens no month that filing would not.
INTEREST_CASES: list[InterestCase] = [
    InterestCase(
        id="a_vault_counts_from_the_day_the_owner_files_from",
        accounts=[MAIN, _VAULT],
        filed_from=date(2026, 3, 15),
        money=[
            interest("1.00", day=date(2026, 1, 5), account_id=_VAULT.id),
            interest("2.00", day=date(2026, 3, 14), account_id=_VAULT.id),
            interest("4.00", day=date(2026, 3, 15), account_id=_VAULT.id),
        ],
        months=[None, None, "4.00", "0.00", "0.00"],
    ),
    InterestCase(
        # As when every other Account is switched off.
        id="a_vault_shown_alone_still_has_its_months",
        accounts=[_VAULT],
        filed_from=date(2026, 3, 15),
        money=[
            interest("2.00", day=date(2026, 2, 5), account_id=_VAULT.id),
            interest("4.00", day=date(2026, 4, 5), account_id=_VAULT.id),
        ],
        months=[None, None, "0.00", "4.00", "0.00"],
    ),
    InterestCase(
        # What can be filed is a row, not the Account's Product.
        id="an_account_filed_from_its_first_money_counts_interest_from_there",
        accounts=[_NO_START],
        filed_from=date(2026, 5, 1),
        money=[
            interest("1.00", day=date(2026, 1, 5), account_id=_NO_START.id),
            money("-9.00", None, day=date(2026, 2, 9), account_id=_NO_START.id),
            interest("4.00", day=date(2026, 2, 9), account_id=_NO_START.id),
        ],
        months=[None, "4.00", "0.00", "0.00", "0.00"],
    ),
    InterestCase(
        id="with_nothing_ever_to_file_interest_opens_nothing",
        accounts=[_VAULT],
        money=[interest("4.00", account_id=_VAULT.id)],
        months=[None] * 5,
    ),
]
