"""The figures of the Statistics page. Pure: no session, no queries, no clock.

`read_period` is the interface: the money that counts, what is shown of it, a
period and today in; the columns, the rows and the totals out. Which money
counts is decided before it gets here (`statistics_service`); what is not in
`Shown` is in no figure, so leaving an Account or a Category out of it is how
one is switched off.

Money comes in signed as the bank writes it. In a line that shows what went
out, money out is positive, and a refund larger than the purchases leaves a
negative figure. A figure is None where there is no data, which is not zero:
nothing was asked about that time yet, or it has not come.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import Enum, auto
from uuid import UUID

from app.core import CategoryKind
from app.models import Account, Category, CategoryGroup
from app.services.statistics_periods import Period, Reach, Span

ZERO = Decimal("0.00")


@dataclass(frozen=True, slots=True)
class Money:
    """One piece of money that counts."""

    day: date
    """The day it counts on: the Purchase Day, or the date of a Reimbursed
    Purchase."""

    amount: Decimal
    """What it did to the owner's money, the fee included."""

    account_id: UUID

    category_id: UUID | None
    """None: not filed yet."""


@dataclass(frozen=True, slots=True)
class Shown:
    """What the page is asked to show, archived and closed included. The
    Accounts share one currency; everything is in the owner's order."""

    accounts: Sequence[Account]
    categories: Sequence[Category]
    groups: Sequence[CategoryGroup]


@dataclass(frozen=True, slots=True)
class Column:
    span: Span
    has_data: bool


@dataclass(frozen=True, slots=True)
class Line:
    """One row of figures."""

    figures: tuple[Decimal | None, ...]
    """One per column, None in a column without data."""

    total: Decimal | None
    """Of the whole period; None when no column has data."""


@dataclass(frozen=True, slots=True)
class CategoryRow:
    category: Category
    line: Line


@dataclass(frozen=True, slots=True)
class GroupRows:
    group: CategoryGroup | None
    """None for the Categories in no group, which come last."""

    categories: tuple[CategoryRow, ...]
    line: Line


@dataclass(frozen=True, slots=True)
class KindRows:
    """The Categories of one Kind under their groups. The owner may put
    Categories of different Kinds in one group: its line here has only
    those of this Kind."""

    groups: tuple[GroupRows, ...]
    line: Line


@dataclass(frozen=True, slots=True)
class NotFiled:
    """Money without a Category, in no total. Each way apart: an unfiled
    salary would otherwise hide an unfiled purchase."""

    money_in: Line
    money_out: Line


@dataclass(frozen=True, slots=True)
class PeriodFigures:
    period: Period
    columns: tuple[Column, ...]
    spending: KindRows
    not_filed: NotFiled


def read_period(
    money: Iterable[Money], shown: Shown, period: Period, today: date
) -> PeriodFigures:
    """The figures of one period.

    `money` may be all there is, not only the period's: without a Filing
    Start it is the first of an Account's money that opens its columns.
    """
    accounts = {account.id for account in shown.accounts}
    # What is dated ahead counts when its day comes.
    counted = [
        piece
        for piece in money
        if piece.account_id in accounts and piece.day <= today
    ]
    columns = _columns(period, _beginning(counted, shown.accounts), today)
    inside = [
        piece for piece in counted if period.first <= piece.day <= period.last
    ]
    return PeriodFigures(
        period=period,
        columns=columns,
        spending=_of_kind(CategoryKind.SPENDING, inside, shown, columns),
        not_filed=_not_filed(inside, columns),
    )


def read_reach(
    accounts: Iterable[Account], money: Iterable[Money], today: date
) -> Reach:
    """How far back the page can be paged: to the earliest Filing Start, or,
    when no Account has one, to the first money. All the Accounts and all the
    money, whatever is shown, so that a switch does not move the ends.

    Coarser than the days a column has data from: one Account without a Filing
    Start, such as a vault, must not take the pages back to its first row.
    """
    starts = [each.filing_start for each in accounts if each.filing_start]
    first = min(starts or [piece.day for piece in money], default=today)
    return Reach(first=first, last=today)


def _beginning(
    money: Iterable[Money], accounts: Iterable[Account]
) -> date | None:
    """The first day any of the Accounts is counted from: its Filing Start,
    or, without one, the day of its first money. None when nothing says."""
    first: dict[UUID, date] = {}
    for piece in money:
        known = first.get(piece.account_id, piece.day)
        first[piece.account_id] = min(known, piece.day)
    days = [
        account.filing_start or first.get(account.id) for account in accounts
    ]
    return min((day for day in days if day is not None), default=None)


def _columns(
    period: Period, beginning: date | None, today: date
) -> tuple[Column, ...]:
    return tuple(
        Column(
            span=span,
            has_data=beginning is not None
            and span.last >= beginning
            and span.first <= today,
        )
        for span in period.columns
    )


class _Way(Enum):
    """Which direction of money a line shows as positive."""

    IN = auto()
    OUT = auto()


def _line(money: Iterable[Money], columns: Sequence[Column], way: _Way) -> Line:
    """These pieces, added up by column. All of them fall in the period."""
    sums = [ZERO] * len(columns)
    for piece in money:
        for index, column in enumerate(columns):
            if piece.day <= column.span.last:
                sums[index] += piece.amount
                break
    # Subtracted, not negated by a multiplication, which makes "-0.00".
    signed = sums if way is _Way.IN else [ZERO - each for each in sums]
    figures = tuple(
        each if column.has_data else None
        for each, column in zip(signed, columns, strict=True)
    )
    known = [each for each in figures if each is not None]
    return Line(figures=figures, total=sum(known, ZERO) if known else None)


def _of_kind(
    kind: CategoryKind,
    money: Sequence[Money],
    shown: Shown,
    columns: Sequence[Column],
) -> KindRows:
    """The rows of one Kind. An archived Category is there only where it has
    money; an active one always is, so that the owner finds it in its place."""
    by_category: dict[UUID, list[Money]] = {}
    for piece in money:
        if piece.category_id is not None:
            by_category.setdefault(piece.category_id, []).append(piece)
    listed = [
        category
        for category in shown.categories
        if category.kind is kind
        and (category.is_active or category.id in by_category)
    ]

    def total(categories: Iterable[Category]) -> Line:
        return _line(
            [
                piece
                for category in categories
                for piece in by_category.get(category.id, ())
            ],
            columns,
            _Way.OUT,
        )

    groups = []
    for group in (*shown.groups, None):
        inside = [
            category
            for category in listed
            if category.group_id == (group.id if group else None)
        ]
        if inside:
            groups.append(
                GroupRows(
                    group=group,
                    categories=tuple(
                        CategoryRow(category=each, line=total([each]))
                        for each in inside
                    ),
                    line=total(inside),
                )
            )
    return KindRows(groups=tuple(groups), line=total(listed))


def _not_filed(money: Sequence[Money], columns: Sequence[Column]) -> NotFiled:
    unfiled = [piece for piece in money if piece.category_id is None]
    return NotFiled(
        money_in=_line(
            [piece for piece in unfiled if piece.amount > ZERO],
            columns,
            _Way.IN,
        ),
        money_out=_line(
            [piece for piece in unfiled if piece.amount < ZERO],
            columns,
            _Way.OUT,
        ),
    )
