"""Spread Payments: the parts they are divided into, and what of them counts.

Expected values are worked out by hand, never copied from the code. TODAY is
20 May 2026, and `MAIN` is filed from 15 March.
"""

from dataclasses import dataclass
from datetime import date
from uuid import uuid4

from app.models import Account, Spread
from app.services.statistics_calculator import Money
from tests.test_data.statistics_cases import MAIN, money


@dataclass(frozen=True)
class PartsCase:
    id: str
    amount: str
    spread: Spread
    months: dict[str, str]
    """What each month comes to, written "2026-03"."""
    days: dict[str, str]
    """What some of the days do."""


# Equal parts for the months and, in a month, for its days; what does not
# divide is in the last of them.
PARTS_CASES: list[PartsCase] = [
    PartsCase(
        id="the_odd_pennies_are_in_the_last_month_and_on_its_last_day",
        amount="-100.00",
        spread=Spread(3, date(2027, 12, 1)),
        months={"2027-12": "-33.33", "2028-01": "-33.33", "2028-02": "-33.34"},
        days={
            "2027-12-01": "-1.07",
            "2027-12-30": "-1.07",
            "2027-12-31": "-1.23",
            # 33.34 over the 29 days of a leap year.
            "2028-02-28": "-1.14",
            "2028-02-29": "-1.42",
        },
    ),
    PartsCase(
        id="less_than_a_penny_a_day_is_all_on_the_last_one",
        amount="0.05",
        spread=Spread(2, date(2026, 4, 1)),
        months={"2026-04": "0.02", "2026-05": "0.03"},
        days={"2026-04-29": "0.00", "2026-04-30": "0.02", "2026-05-31": "0.03"},
    ),
]


@dataclass(frozen=True)
class SpreadCase:
    id: str
    payment: Money
    months: list[str | None]
    """Spending from January to May; None where there is no data."""
    account: Account = MAIN


_NO_START = Account(id=uuid4(), filing_start=None)

# What of the parts is in a figure: the days from the one the Account counts
# from to today.
SPREAD_CASES: list[SpreadCase] = [
    SpreadCase(
        # 155.00 in May, 5.00 a day.
        id="the_days_to_come_are_not_there_yet",
        payment=money("-310.00", spread=Spread(2, date(2026, 5, 1))),
        months=[None, None, "0.00", "0.00", "100.00"],
    ),
    SpreadCase(
        # 310.00 in March, 10.00 a day, 17 days of it.
        id="one_made_before_the_filing_start_counts_from_that_day_on",
        payment=money(
            "-620.00",
            day=date(2026, 1, 10),
            spread=Spread(2, date(2026, 3, 1)),
        ),
        months=[None, None, "170.00", "310.00", "0.00"],
    ),
    SpreadCase(
        id="one_still_to_be_made_has_no_parts_yet",
        payment=money(
            "-310.00",
            day=date(2026, 5, 21),
            spread=Spread(2, date(2026, 4, 1)),
        ),
        months=[None, None, "0.00", "0.00", "0.00"],
    ),
    # Without a Filing Start an Account is filed from the beginning: nothing of
    # a payment is cut off, and all of it is there once its months are over.
    SpreadCase(
        # 28.00 in each of the two months.
        id="without_a_filing_start_the_parts_before_the_payment_count_too",
        account=_NO_START,
        payment=money(
            "-56.00",
            day=date(2026, 2, 15),
            account_id=_NO_START.id,
            spread=Spread(2, date(2026, 1, 1)),
        ),
        months=["28.00", "28.00", "0.00", "0.00", "0.00"],
    ),
    SpreadCase(
        id="parts_after_the_first_payment_do_not_open_the_page_later",
        account=_NO_START,
        payment=money(
            "-60.00",
            day=date(2026, 2, 15),
            account_id=_NO_START.id,
            spread=Spread(2, date(2026, 6, 1)),
        ),
        months=[None, "0.00", "0.00", "0.00", "0.00"],
    ),
]
