"""The parts of a Spread Payment. Pure: no session, no queries, no clock.

It is divided equally between the months it covers, and the part of a month
between its days, so that a week and a day have their share too. Which of the
parts count is not decided here (`statistics_calculator`).
"""

from datetime import date, timedelta
from decimal import ROUND_DOWN, Decimal

from app.models import Spread
from app.services.statistics_periods import month_span

_DAY = timedelta(days=1)
_PENNY = Decimal("0.01")


def day_parts(amount: Decimal, spread: Spread) -> list[tuple[date, Decimal]]:
    """What falls on each day of the months covered, in order. Together it is
    the amount, to the penny."""
    parts = []
    month = month_span(spread.first_month)
    for part in _equal(amount, spread.months):
        parts += zip(month.days, _equal(part, len(month.days)), strict=True)
        month = month_span(month.last + _DAY)
    return parts


def _equal(amount: Decimal, count: int) -> list[Decimal]:
    """Whole pennies, what is left over in the last part. Rounded towards
    zero, so that no part has the other sign."""
    part = (amount / count).quantize(_PENNY, ROUND_DOWN)
    return [part] * (count - 1) + [amount - part * (count - 1)]
