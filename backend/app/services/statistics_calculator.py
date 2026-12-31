"""The figures of the Statistics page. Pure: no session, no queries, no clock.

`read_period` is the interface: the money that counts, what is shown of it, a
period and today in; the columns, the rows and the totals out. Which money
counts is decided before it gets here (`statistics_service`); what is not in
`Shown` is in no figure, so leaving an Account or a Category out of it is how
one is switched off. `read_entries` says what one of the figures is made of: a
`Line` keeps the pieces it was added up from, so the two cannot disagree.

Money comes in signed as the bank writes it. In a line that shows what went
out, money out is positive, and a refund larger than the purchases leaves a
negative figure. A figure is None where there is no data, which is not zero:
nothing was asked about that time yet, or it has not come.
"""

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from enum import Enum, auto
from uuid import UUID

from app.core import CategoryKind, EntryKind, Scale, StatisticsRow
from app.models import Account, Category, CategoryGroup, Spread
from app.services.statistics_periods import Period, Reach, Span
from app.services.statistics_spread import day_parts

ZERO = Decimal("0.00")

_RATE = Decimal("0.001")
"""A Savings Rate is given to a tenth of a per cent."""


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
    """None: not filed yet, or interest."""

    transaction_id: UUID
    """The Transaction it is in. For what a Reimbursement was split into, the
    transfer it follows: the earliest."""

    kind: EntryKind = EntryKind.TRANSACTION

    purchase_id: UUID | None = None
    """The Reimbursed Purchase it is, if it is one."""

    paid_back: date | None = None
    """Of a Reimbursed Purchase, the day of that transfer: the Account was in
    use then, which the date of the purchase does not say."""

    is_interest: bool = False
    """Income by itself: it has no Category and is never asked for one."""

    spread: Spread | None = None
    """Of a Spread Payment that is to be read by its parts, the months it
    covers; None when it counts as paid. Then `day` is only the day it was
    paid, which may be before the Filing Start."""

    whole: Decimal | None = None
    """Of a part of a Spread Payment: the amount of all of it."""

    @property
    def first_day(self) -> date:
        """The first day any of it counts on. That of a payment read by its
        parts can be before the day it was paid."""
        if self.spread is None:
            return self.day
        return min(self.day, self.spread.first_month)

    @property
    def is_left_to_file(self) -> bool:
        """Whether it still needs a Category. An amount of nothing does not:
        it would change no figure."""
        return (
            self.category_id is None
            and not self.is_interest
            and self.amount != ZERO
        )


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
    """Whether any row has a figure in it."""

    is_reached: bool
    """Whether all the statements go as far as its first day. Where they do
    not, a row has a figure only if it has money: a zero would say that
    nothing was spent, when it is not known."""


class Way(Enum):
    """Which direction of money a line shows as positive."""

    IN = auto()
    OUT = auto()

    @classmethod
    def of(cls, kind: CategoryKind) -> Way:
        return cls.IN if kind is CategoryKind.INCOME else cls.OUT

    def shown(self, amount: Decimal) -> Decimal:
        # Subtracted, not negated by a multiplication, which makes "-0.00".
        return amount if self is Way.IN else ZERO - amount


@dataclass(frozen=True, slots=True)
class Line:
    """One row of figures."""

    figures: tuple[Decimal | None, ...]
    """One per column, None where there is nothing to say (`Column`)."""

    total: Decimal | None
    """Of the whole period; None when no column has a figure."""

    pieces: tuple[Money, ...]
    """What the total is the sum of, in no order, as it came in."""

    way: Way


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
class WhatIsLeft:
    """What the whole period comes to. Every figure is None in one without
    data."""

    net_income: Decimal | None
    """Income less spending. What was put aside comes out of it and does not
    reduce it (GLOSSARY: Net Income)."""

    savings_rate: Decimal | None
    """Net Income as a share of income: 0.25 is a quarter. None without
    income, and for a week, where the salary either is or is not."""

    from_earlier_money: Decimal | None
    """The part of the savings that was more than Net Income, so came from
    money the owner already had. None when there is no such part."""

    provisional: bool
    """Whether the period has money that is not filed, so is in no total."""


@dataclass(frozen=True, slots=True)
class Figures:
    """The rows over some columns, whatever these are."""

    columns: tuple[Column, ...]
    spending: KindRows
    income: KindRows
    """Its line has the interest too, which is in none of the groups."""

    interest: Line
    savings: KindRows
    """What was put aside. Below zero when more was taken back."""

    not_filed: NotFiled


@dataclass(frozen=True, slots=True)
class PeriodFigures(Figures):
    period: Period
    what_is_left: WhatIsLeft


def read_period(
    money: Iterable[Money],
    shown: Shown,
    period: Period,
    today: date,
    *,
    filed_from: date | None = None,
    data_through: date | None = None,
) -> PeriodFigures:
    """The figures of one period.

    `money` may be all there is, not only the period's: without a Filing
    Start it is the first of an Account's money that opens its columns.
    `filed_from` is the day an Account with interest and nothing to file, such
    as a vault, counts from, as nothing about it says: the first day of the
    `Reach`. Without it such an Account does not count at all. `data_through` is
    the last day all the Accounts shown have data for; None when that is not
    known, and then every day through today is taken to have it.
    """
    figures = _read_figures(
        money, shown, period.columns, today, filed_from, data_through
    )
    return PeriodFigures(
        columns=figures.columns,
        spending=figures.spending,
        income=figures.income,
        interest=figures.interest,
        savings=figures.savings,
        not_filed=figures.not_filed,
        period=period,
        what_is_left=_what_is_left(figures, period.scale),
    )


def _read_figures(
    money: Iterable[Money],
    shown: Shown,
    spans: Sequence[Span],
    today: date,
    filed_from: date | None,
    data_through: date | None = None,
) -> Figures:
    """Over spans of days that follow each other without a gap."""
    counted = what_counts(money, shown.accounts, today, filed_from)
    # Without what is switched off, which must not open a column either.
    listed = {category.id for category in shown.categories}
    inside = [
        piece
        for piece in counted.money
        if spans[0].first <= piece.day <= spans[-1].last
        and (piece.category_id is None or piece.category_id in listed)
    ]
    columns = _columns(
        spans,
        min(counted.beginnings.values(), default=None),
        today,
        data_through,
        {piece.day for piece in inside},
    )
    interest = [piece for piece in inside if piece.is_interest]
    return Figures(
        columns=columns,
        spending=_of_kind(CategoryKind.SPENDING, inside, shown, columns),
        income=_of_kind(CategoryKind.INCOME, inside, shown, columns, interest),
        interest=_line(interest, columns, Way.IN),
        savings=_of_kind(CategoryKind.SAVINGS, inside, shown, columns),
        not_filed=_not_filed(inside, columns),
    )


@dataclass(frozen=True, slots=True)
class Cell:
    """One figure of the page: a row, and the days of a column or, for a
    total, of the whole period."""

    row: StatisticsRow
    span: Span
    kind: CategoryKind | None = None
    """Of a KIND and a GROUP."""

    group_id: UUID | None = None
    """Of a GROUP: None for the Categories in none."""

    category_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class Entry:
    """One piece of the money behind a figure, or the parts of one payment."""

    money: Money
    amount: Decimal
    """Signed as the figure is, so that the entries add up to it: in a line of
    what went out, money out is positive."""

    whole: Decimal | None
    """Of a part of a Spread Payment: all of it, signed likewise."""


def read_entries(
    money: Iterable[Money],
    shown: Shown,
    cell: Cell,
    today: date,
    *,
    filed_from: date | None = None,
) -> list[Entry]:
    """What one figure is made of, in no order. The arguments are those of
    `read_period`. Nothing for a row that is not there: another user's
    Category, or one that is switched off.

    The figure is read again, as the only column, for the pieces its line was
    added up from: there is no second rule of what is in a row. Where the data
    ends is not asked: it decides which zeros are shown, not what is in them.
    """
    figures = _read_figures(money, shown, (cell.span,), today, filed_from)
    line = _line_of(figures, cell)
    if line is None:
        return []
    return [
        Entry(
            money=piece,
            amount=line.way.shown(piece.amount),
            whole=None if piece.whole is None else line.way.shown(piece.whole),
        )
        for piece in _parts_together(line.pieces)
    ]


def _parts_together(pieces: Iterable[Money]) -> list[Money]:
    """The parts of one payment as one piece, on the last of their days: a
    month of rent is not thirty rows."""
    together = []
    parts: dict[UUID, Money] = {}
    for piece in pieces:
        if piece.kind is not EntryKind.PART:
            together.append(piece)
            continue
        known = parts.get(piece.transaction_id)
        parts[piece.transaction_id] = (
            piece
            if known is None
            else replace(
                known,
                day=max(known.day, piece.day),
                amount=known.amount + piece.amount,
            )
        )
    return [*together, *parts.values()]


def _line_of(page: Figures, cell: Cell) -> Line | None:
    kinds = {
        CategoryKind.SPENDING: page.spending,
        CategoryKind.INCOME: page.income,
        CategoryKind.SAVINGS: page.savings,
    }
    match cell.row:
        case StatisticsRow.INTEREST:
            return page.interest
        case StatisticsRow.NOT_FILED_IN:
            return page.not_filed.money_in
        case StatisticsRow.NOT_FILED_OUT:
            return page.not_filed.money_out
        case StatisticsRow.KIND:
            return kinds[cell.kind].line if cell.kind else None
        case StatisticsRow.GROUP:
            lines = (
                rows.line
                for rows in (kinds[cell.kind].groups if cell.kind else ())
                if (rows.group.id if rows.group else None) == cell.group_id
            )
        case StatisticsRow.CATEGORY:
            lines = (
                row.line
                for kind in kinds.values()
                for rows in kind.groups
                for row in rows.categories
                if row.category.id == cell.category_id
            )
    return next(lines, None)


def read_reach(
    accounts: Iterable[Account], money: Iterable[Money], today: date
) -> Reach:
    """How far back the page can be paged: to the earliest Filing Start, or,
    when no Account has one, to the first day of the money that can be filed.
    All the Accounts and all the money, whatever is shown, so that a switch
    does not move the ends.

    Coarser than the days a column has data from: one Account without a Filing
    Start, such as a vault, must not take the pages back to its first row.
    """
    starts = [each.filing_start for each in accounts if each.filing_start]
    fileable = [
        piece.first_day
        for piece in money
        if not piece.is_interest and piece.day <= today
    ]
    first = min(starts or fileable, default=today)
    return Reach(first=first, last=today)


@dataclass(frozen=True, slots=True)
class Counted:
    """The money of some Accounts as it is added up."""

    money: tuple[Money, ...]
    """Each piece on its day; of a Spread Payment that is read by its parts,
    one for each day it covers so far."""

    beginnings: Mapping[UUID, date]
    """The day each Account is counted from (`beginnings_of`)."""


def what_counts(
    money: Iterable[Money],
    accounts: Collection[Account],
    today: date,
    filed_from: date | None = None,
) -> Counted:
    """What is there of these Accounts by today. Everything a page shows is
    read from here, so that "as paid" and "spread" are one choice.

    Of a payment read by its parts, those before the Filing Start of its
    Account are left out. One without a Filing Start is filed from the
    beginning, so none of its parts are.
    """
    ids = {account.id for account in accounts}
    # What is dated ahead counts when its day comes.
    come = [
        piece
        for piece in money
        if piece.account_id in ids and piece.day <= today
    ]
    beginnings = beginnings_of(come, accounts, filed_from)
    counted = []
    for piece in come:
        beginning = beginnings.get(piece.account_id, date.max)
        if piece.spread is not None:
            counted += [
                part
                for part in _parts(piece, piece.spread)
                if beginning <= part.day <= today
            ]
        elif not piece.is_interest or piece.day >= beginning:
            counted.append(piece)
    return Counted(money=tuple(counted), beginnings=beginnings)


def _parts(payment: Money, spread: Spread) -> list[Money]:
    return [
        replace(
            payment,
            day=day,
            amount=amount,
            kind=EntryKind.PART,
            spread=None,
            whole=payment.amount,
        )
        for day, amount in day_parts(payment.amount, spread)
    ]


def beginnings_of(
    money: Iterable[Money],
    accounts: Iterable[Account],
    filed_from: date | None = None,
) -> dict[UUID, date]:
    """The day each of the Accounts is counted from: its Filing Start, or,
    without one, the first day of its money that is filed or could be.
    Interest is not: an Account with nothing else counts from `filed_from`.
    One that nothing says anything of is left out."""
    first: dict[UUID, date] = {}
    with_interest: set[UUID] = set()
    for piece in money:
        if piece.is_interest:
            with_interest.add(piece.account_id)
            continue
        known = first.get(piece.account_id, piece.first_day)
        first[piece.account_id] = min(known, piece.first_day)
    beginnings = {}
    for account in accounts:
        day = account.filing_start or first.get(account.id)
        if day is None and account.id in with_interest:
            day = filed_from
        if day is not None:
            beginnings[account.id] = day
    return beginnings


def _columns(
    spans: Iterable[Span],
    beginning: date | None,
    today: date,
    data_through: date | None,
    days_with_money: Collection[date],
) -> tuple[Column, ...]:
    columns = []
    for span in spans:
        is_reached = data_through is None or span.first <= data_through
        columns.append(
            Column(
                span=span,
                has_data=beginning is not None
                and span.last >= beginning
                and span.first <= today
                and (
                    is_reached
                    or any(
                        span.first <= day <= span.last
                        for day in days_with_money
                    )
                ),
                is_reached=is_reached,
            )
        )
    return tuple(columns)


def _line(money: Sequence[Money], columns: Sequence[Column], way: Way) -> Line:
    """These pieces, added up by column. All of them fall in the period."""
    sums = [ZERO if column.is_reached else None for column in columns]
    for piece in money:
        for index, column in enumerate(columns):
            if piece.day <= column.span.last:
                sums[index] = (sums[index] or ZERO) + piece.amount
                break
    figures = tuple(
        way.shown(each) if column.has_data and each is not None else None
        for each, column in zip(sums, columns, strict=True)
    )
    known = [each for each in figures if each is not None]
    return Line(
        figures=figures,
        total=sum(known, ZERO) if known else None,
        pieces=tuple(money),
        way=way,
    )


def _of_kind(
    kind: CategoryKind,
    money: Sequence[Money],
    shown: Shown,
    columns: Sequence[Column],
    without_category: Sequence[Money] = (),
) -> KindRows:
    """The rows of one Kind. An archived Category is there only where it has
    money; an active one always is, so that the owner finds it in its place.
    `without_category` is money of this Kind that is in its line alone."""
    way = Way.of(kind)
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

    def total(
        categories: Iterable[Category], besides: Iterable[Money] = ()
    ) -> Line:
        filed = [
            piece
            for category in categories
            for piece in by_category.get(category.id, ())
        ]
        return _line([*filed, *besides], columns, way)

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
    return KindRows(groups=tuple(groups), line=total(listed, without_category))


def _not_filed(money: Sequence[Money], columns: Sequence[Column]) -> NotFiled:
    unfiled = [piece for piece in money if piece.is_left_to_file]
    return NotFiled(
        money_in=_line(
            [piece for piece in unfiled if piece.amount > ZERO],
            columns,
            Way.IN,
        ),
        money_out=_line(
            [piece for piece in unfiled if piece.amount < ZERO],
            columns,
            Way.OUT,
        ),
    )


def _what_is_left(figures: Figures, scale: Scale) -> WhatIsLeft:
    income = figures.income.line
    spending = figures.spending.line
    savings = figures.savings.line
    not_filed = figures.not_filed
    provisional = bool(not_filed.money_in.total or not_filed.money_out.total)
    if income.total is None or spending.total is None:
        return WhatIsLeft(
            net_income=None,
            savings_rate=None,
            from_earlier_money=None,
            provisional=provisional,
        )
    net_income = income.total - spending.total
    # Spending above income is no savings: it adds nothing to what was put
    # aside out of earlier money.
    from_earlier = (savings.total or ZERO) - max(net_income, ZERO)
    return WhatIsLeft(
        net_income=net_income,
        savings_rate=(
            _share(net_income, income.total)
            if income.total > ZERO and scale is not Scale.WEEK
            else None
        ),
        from_earlier_money=from_earlier if from_earlier > ZERO else None,
        provisional=provisional,
    )


def _share(part: Decimal, whole: Decimal) -> Decimal:
    # Zero is added, as rounding a small negative makes "-0.000".
    return (part / whole).quantize(_RATE) + ZERO
