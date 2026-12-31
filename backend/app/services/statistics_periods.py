"""The periods of the Statistics page and their columns. Pure: no session, no
queries, no clock.

A period is what one table covers: the year, the month or the week a day is
in. Its columns are spans of whole days that follow each other without a gap
and together are the period. Everything the page knows of dates comes from
here.
"""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta

from app.core import Scale

_DAY = timedelta(days=1)


@dataclass(frozen=True, slots=True)
class Span:
    """Whole days, both ends included."""

    first: date
    last: date

    @property
    def days(self) -> tuple[date, ...]:
        count = (self.last - self.first).days + 1
        return tuple(self.first + index * _DAY for index in range(count))


@dataclass(frozen=True, slots=True)
class Period:
    scale: Scale
    columns: tuple[Span, ...]

    @property
    def first(self) -> date:
        return self.columns[0].first

    @property
    def last(self) -> date:
        return self.columns[-1].last


def period_of(scale: Scale, day: date) -> Period:
    """The period of this scale that the day is in."""
    match scale:
        case Scale.YEAR:
            return year_of(day)
        case Scale.MONTH:
            return month_of(day)
        case Scale.WEEK:
            return week_of(day)


def year_of(day: date) -> Period:
    """The calendar year this day is in, by months."""
    return Period(
        scale=Scale.YEAR,
        columns=tuple(
            month_span(date(day.year, month, 1)) for month in range(1, 13)
        ),
    )


def month_of(day: date) -> Period:
    """The calendar month this day is in, by weeks. Those at its edges are cut
    there, so that the weeks add up to the month."""
    month = month_span(day)
    weeks = []
    first = month.first
    while first <= month.last:
        sunday = first + (6 - first.weekday()) * _DAY
        weeks.append(Span(first=first, last=min(sunday, month.last)))
        first = sunday + _DAY
    return Period(scale=Scale.MONTH, columns=tuple(weeks))


def week_of(day: date) -> Period:
    """The week this day is in, Monday to Sunday, by days. Whole, also across
    two months or years, so that weeks compare."""
    monday = day - day.weekday() * _DAY
    days = [monday + index * _DAY for index in range(7)]
    return Period(
        scale=Scale.WEEK,
        columns=tuple(Span(first=each, last=each) for each in days),
    )


def month_span(day: date) -> Span:
    """The whole calendar month this day is in."""
    return Span(
        first=day.replace(day=1),
        last=day.replace(day=monthrange(day.year, day.month)[1]),
    )


@dataclass(frozen=True, slots=True)
class Reach:
    """The days the page can be paged over. The pages end with the periods
    these two days are in."""

    first: date
    """May be ahead, for one who is to file from a day to come."""

    last: date
    """Today."""

    def period(self, scale: Scale, day: date | None) -> Period:
        """The period that is shown for this day: the current one without a
        day, or for one still to come. A day before the reach is obeyed: a
        month of the year's table is opened whether paging leads there or not.
        """
        return period_of(scale, min(day or self.last, self.last))

    def before(self, period: Period) -> date | None:
        """A day of the period before this one, None at the end. It is within
        the reach, so that a shorter period opened from it is too."""
        if period.first <= self.first:
            return None
        previous = period_of(period.scale, period.first - _DAY)
        return max(previous.first, self.first)

    def after(self, period: Period) -> date | None:
        """The first day of the period after this one, None in the current
        one."""
        return None if period.last >= self.last else period.last + _DAY
