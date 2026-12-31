"""The periods of the Statistics page and their columns. Pure: no session, no
queries, no clock.

A period is what one table covers; its columns are spans of whole days that
follow each other without a gap and together are the period. Everything the
page knows of dates comes from here.
"""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class Span:
    """Whole days, both ends included."""

    first: date
    last: date


@dataclass(frozen=True, slots=True)
class Period:
    columns: tuple[Span, ...]

    @property
    def first(self) -> date:
        return self.columns[0].first

    @property
    def last(self) -> date:
        return self.columns[-1].last


def _month(year: int, month: int) -> Span:
    return Span(
        first=date(year, month, 1),
        last=date(year, month, monthrange(year, month)[1]),
    )


def year_of(day: date) -> Period:
    """The calendar year this day is in, by months."""
    return Period(
        columns=tuple(_month(day.year, month) for month in range(1, 13))
    )
