"""How far the data goes, and what differs from a Typical Month. Pure: no
session, no queries, no clock.

`compare_month` is the interface: the money that counts, what is shown of it,
a month and today in; what the month is compared to, which months are full and
why the others are not, the differences and the pace out.

Both functions are told the Accounts that have something to file, with the day
each is reconciled through (None: nothing booked yet). An Account that is not
among them, such as a vault with only interest, is waited for by nobody.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from statistics import median
from uuid import UUID

from app.core import CategoryKind, ComparedTo, LeftOutReason
from app.models import Account, Category
from app.services.statistics_calculator import (
    ZERO,
    Money,
    Shown,
    Way,
    what_counts,
)
from app.services.statistics_periods import DAY, Span, month_span
from app.services.statistics_spread import PENNY

MONTHS_NEEDED = 3
"""How many full months there must be for a Typical Month."""

CheckedThrough = Mapping[UUID, date | None]


@dataclass(frozen=True, slots=True)
class DataThrough:
    day: date | None
    """The last day all the data is there for. None when that is not known, or
    no Account has anything to file."""

    behind: tuple[Account, ...]
    """Those whose statements end there while another's go further. None of
    them when all end on the same day."""


@dataclass(frozen=True, slots=True)
class LeftOutMonth:
    """A month that is over and not full."""

    month: Span
    reason: LeftOutReason
    """The first that holds, in the order the owner can do something about
    them: a month the statements do not reach is not filed yet either."""

    accounts: tuple[Account, ...]
    """Those it is because of."""


@dataclass(frozen=True, slots=True)
class Difference:
    """One figure of the month against what is usual, signed as the table
    shows it: money out is positive, except for income."""

    amount: Decimal
    usual: Decimal

    @property
    def difference(self) -> Decimal:
        return self.amount - self.usual


@dataclass(frozen=True, slots=True)
class CategoryChange:
    category: Category
    difference: Difference


@dataclass(frozen=True, slots=True)
class PaceDay:
    """Spending from the 1st of the month through this day."""

    day: date
    spent: Decimal
    usual: Decimal
    """The median of what the other months had spent by the same day: of the
    sums so far, not the sum of a median for each day."""


@dataclass(frozen=True, slots=True)
class Comparison:
    month: Span
    compared_to: ComparedTo
    compared_with: tuple[Span, ...]
    """The months that say what is usual: the full ones, or the previous one
    alone."""

    waits_for_data: bool
    """Whether it is compared to nothing only because the data does not reach
    this month yet: there are months to compare it to."""

    through: date | None
    """The last day of the month that is compared, and of as many days of the
    others. Its own last day for a month that is over; None when there is
    nothing to compare it to."""

    full_months: tuple[Span, ...]
    """Those there are to compare it to, so without the month itself."""

    left_out: tuple[LeftOutMonth, ...]
    spending: Difference | None
    """All of it. What is usual is the median of the totals, which is not the
    sum of the medians of the Categories."""

    pace: tuple[PaceDay, ...]
    """How spending got there, a day at a time: from the 1st to `through`,
    where it is the two figures of `spending`."""

    changes: tuple[CategoryChange, ...]
    """The Categories that differ, the largest difference first."""


def read_data_through(
    accounts: Iterable[Account], checked: CheckedThrough
) -> DataThrough:
    """The earliest day the Accounts shown are reconciled through."""
    waited_for = _waited_for(accounts, checked)
    days = [checked[account.id] for account in waited_for]
    known = [day for day in days if day is not None]
    earliest = min(known) if known and len(known) == len(days) else None
    return DataThrough(
        day=earliest,
        behind=tuple(
            account
            for account in waited_for
            if checked[account.id] == earliest
            and (earliest is None or max(known) > earliest)
        ),
    )


def compare_month(
    money: Collection[Money],
    shown: Shown,
    day: date,
    today: date,
    checked: CheckedThrough,
) -> Comparison:
    """The month this day is in, against the median of the full months, or,
    before there are three, against the previous month. The month is not one
    of the full ones, even when it is over and full: it would be compared to
    itself in part, and look more usual than it is.

    `money` is all there is, not only the month's. The month itself must be
    counted from its first day, as the previous one must: part of a month
    would look like a cheap one.
    """
    come = what_counts(money, shown.accounts, today).money
    filed = [account for account in shown.accounts if account.id in checked]
    beginnings = _whole_from(money, filed, today)
    month = month_span(day)
    every_full, left_out = _full_months(come, filed, beginnings, today, checked)
    full = tuple(each for each in every_full if each != month)

    previous = month_span(month.first - DAY)
    data_through = read_data_through(filed, checked).day
    through = min(data_through or date.min, month.last, today)
    compared_to, against = ComparedTo.NOTHING, ()
    if _is_whole(month, beginnings):
        if len(full) >= MONTHS_NEEDED:
            compared_to, against = ComparedTo.TYPICAL_MONTH, full
        elif _is_whole(previous, beginnings):
            compared_to, against = ComparedTo.PREVIOUS_MONTH, (previous,)
    if not against or through < month.first:
        return Comparison(
            month=month,
            compared_to=ComparedTo.NOTHING,
            compared_with=(),
            waits_for_data=bool(against),
            through=None,
            full_months=full,
            left_out=left_out,
            spending=None,
            pace=(),
            changes=(),
        )

    def compared(by_day: Mapping[date, Decimal], last: date) -> Difference:
        """The month through this day, beside as many days of the others."""
        return _difference(
            by_day,
            Span(first=month.first, last=last),
            [_same_days(each, month, last) for each in against],
        )

    changes = [
        CategoryChange(
            category=category,
            difference=compared(
                _by_day(come, [category], Way.of(category.kind)), through
            ),
        )
        for category in shown.categories
    ]
    spent = _by_day(
        come,
        [
            category
            for category in shown.categories
            if category.kind is CategoryKind.SPENDING
        ],
        Way.of(CategoryKind.SPENDING),
    )
    days = [
        (day, compared(spent, day))
        for day in Span(first=month.first, last=through).days
    ]
    return Comparison(
        month=month,
        compared_to=compared_to,
        compared_with=against,
        waits_for_data=False,
        through=through,
        full_months=full,
        left_out=left_out,
        spending=days[-1][1],
        pace=tuple(
            PaceDay(day=day, spent=each.amount, usual=each.usual)
            for day, each in days
        ),
        changes=tuple(
            sorted(
                (each for each in changes if each.difference.difference),
                key=lambda each: abs(each.difference.difference),
                reverse=True,
            )
        ),
    )


def _waited_for(
    accounts: Iterable[Account], checked: CheckedThrough
) -> list[Account]:
    """The Accounts the data can be behind because of. A closed one gets no
    more statements, so it holds nobody back; closed ones alone go as far as
    the last of them."""
    filed = [account for account in accounts if account.id in checked]
    return [account for account in filed if account.is_active] or sorted(
        filed, key=lambda account: checked[account.id] or date.min
    )[-1:]


def _whole_from(
    money: Iterable[Money], accounts: Iterable[Account], today: date
) -> dict[UUID, date]:
    """The day from which the months of each Account can be whole: its Filing
    Start or, without one, the 1st of the month of its first Transaction. That
    month has all there is of the Account, whatever day the first one was on.

    Not the day `what_counts` begins at. That may be of a purchase that was
    paid back later, or of a part of a payment, and says nothing of whether
    the Account was in use. One that has nothing yet is left out.
    """
    first: dict[UUID, date] = {}
    for piece in money:
        day = piece.paid_back or piece.day
        if not piece.is_interest and day <= today:
            first[piece.account_id] = min(
                first.get(piece.account_id, day), day.replace(day=1)
            )
    beginnings = {}
    for account in accounts:
        day = account.filing_start or first.get(account.id)
        if day is not None:
            beginnings[account.id] = day
    return beginnings


def _full_months(
    money: Sequence[Money],
    filed: Sequence[Account],
    beginnings: Mapping[UUID, date],
    today: date,
    checked: CheckedThrough,
) -> tuple[tuple[Span, ...], tuple[LeftOutMonth, ...]]:
    """The months that are over, from the first an Account is filed in: the
    full ones, and the rest with the reason. The current month is in neither:
    it is not over on its last day, whatever is booked by then."""
    full, left_out = [], []
    waited_for = _waited_for(filed, checked)
    month = month_span(min(beginnings.values(), default=today))
    while month.last < month_span(today).first:
        not_filed = {
            piece.account_id
            for piece in money
            if piece.is_left_to_file and month.first <= piece.day <= month.last
        }
        reasons = (
            (
                LeftOutReason.FILED_FROM_LATER,
                [
                    account
                    for account in filed
                    if beginnings.get(account.id, month.first) > month.first
                ],
            ),
            (
                LeftOutReason.DATA_ENDS_EARLIER,
                [
                    account
                    for account in waited_for
                    if (checked[account.id] or date.min) < month.last
                ],
            ),
            (
                LeftOutReason.NOT_FILED,
                [account for account in filed if account.id in not_filed],
            ),
        )
        for reason, accounts in reasons:
            if accounts:
                left_out.append(
                    LeftOutMonth(
                        month=month, reason=reason, accounts=tuple(accounts)
                    )
                )
                break
        else:
            full.append(month)
        month = month_span(month.last + DAY)
    return tuple(full), tuple(left_out)


def _is_whole(month: Span, beginnings: Mapping[UUID, date]) -> bool:
    """Whether every Account with something to file is filed from its first day
    on."""
    return bool(beginnings) and max(beginnings.values()) <= month.first


def _same_days(other: Span, month: Span, through: date) -> Span:
    """As many days of another month as this one is compared through: all of
    them for a month that is over, and never more than the other has."""
    if through == month.last:
        return other
    return Span(
        first=other.first,
        last=min(other.last, other.first + (through - month.first)),
    )


def _by_day(
    money: Iterable[Money], categories: Collection[Category], way: Way
) -> dict[date, Decimal]:
    """What these Categories come to on each day that has any, signed as
    their rows are."""
    ids = {category.id for category in categories}
    by_day: dict[date, Decimal] = {}
    for piece in money:
        if piece.category_id in ids:
            by_day[piece.day] = by_day.get(piece.day, ZERO) + way.shown(
                piece.amount
            )
    return by_day


def _difference(
    by_day: Mapping[date, Decimal], now: Span, usual: Sequence[Span]
) -> Difference:
    def amount(span: Span) -> Decimal:
        return sum((by_day.get(day, ZERO) for day in span.days), ZERO)

    middle = median(amount(span) for span in usual)
    return Difference(
        amount=amount(now),
        # An even number of months can put it between two pennies; zero is
        # added, as rounding a small negative makes "-0.00".
        usual=middle.quantize(PENNY) + ZERO,
    )
