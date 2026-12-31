from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core import (
    CategoryKind,
    ComparedTo,
    Currency,
    EntryKind,
    LeftOutReason,
    Scale,
    StatisticsRow,
)
from app.schemas.dates import SensibleDate
from app.schemas.reimbursements import PurchaseResponse
from app.schemas.transactions import TransactionResponse


class StatisticsSwitches(BaseModel):
    """How the whole page is read: a currency, what the User switched off, and
    whether a payment that covers several months counts as paid or spread. The
    query of every part of it extends this one, so that no two of them
    disagree.

    The hidden ones are named and not the shown, so that a Category created
    tomorrow is shown."""

    model_config = ConfigDict(extra="forbid")

    currency: Currency | None = Field(
        default=None,
        description=(
            "The currency to show; they are never added up. Without one, or "
            "with one no Account is in, that of the first Account."
        ),
    )
    hidden_category_id: list[UUID] = Field(
        default=[],
        description=(
            "Categories to leave out of every figure. One that is not the "
            "User's is ignored: a bookmark outlives what it names."
        ),
    )
    hidden_account_id: list[UUID] = Field(
        default=[],
        description=(
            "Accounts to leave out, with all their money, filed or not. One "
            "that is not the User's is ignored."
        ),
    )
    spread: bool = Field(
        default=False,
        description=(
            "Whether a payment that covers several months counts in equal "
            "parts over them, the days before the Filing Start and those to "
            "come left out. Otherwise it counts as paid: all of it on its day."
        ),
    )


class StatisticsQuery(StatisticsSwitches):
    """What the page is asked for."""

    scale: Scale = Field(
        default=Scale.YEAR,
        description=(
            "How long a period: a year by months, a month by weeks or a week "
            "by days."
        ),
    )
    day: SensibleDate | None = Field(
        default=None,
        description=(
            "Any day of the period. Without one, or with one still to come, "
            "the current period."
        ),
    )


class StatisticsEntriesQuery(StatisticsSwitches):
    """Which figure to look behind."""

    first: date = Field(
        description=(
            "The first day of the figure's column or, for a total, of the "
            "period."
        )
    )
    last: date = Field(description="The last one.")
    row: StatisticsRow = Field(
        description=(
            "The row the figure is in: a Category by its `category_id`, a "
            "group by its `kind` and `group_id`, the total of a `kind`; the "
            "others need no more."
        )
    )
    kind: CategoryKind | None = Field(
        default=None, description="For a `group` and a `kind`."
    )
    group_id: UUID | None = Field(
        default=None,
        description=("For a `group`. Without one, the Categories in no group."),
    )
    category_id: UUID | None = Field(
        default=None, description="For a `category`."
    )

    @model_validator(mode="after")
    def _names_its_row(self) -> StatisticsEntriesQuery:
        needed = {
            StatisticsRow.CATEGORY: "category_id",
            StatisticsRow.GROUP: "kind",
            StatisticsRow.KIND: "kind",
        }.get(self.row)
        if needed is not None and getattr(self, needed) is None:
            raise ValueError(f"{self.row} needs {needed}")
        return self


class ComparisonQuery(StatisticsSwitches):
    """What a comparison is asked for."""

    day: SensibleDate | None = Field(
        default=None,
        description=(
            "Any day of the month. Without one, or with one still to come, "
            "the current month."
        ),
    )


class SpanResponse(BaseModel):
    """Whole days, both ends included."""

    first: date
    last: date

    @classmethod
    def of(cls, span, /) -> SpanResponse:
        return cls(first=span.first, last=span.last)


class NamedAccountResponse(BaseModel):
    account_id: UUID
    name: str

    @classmethod
    def of(cls, account, /) -> NamedAccountResponse:
        return cls(account_id=account.id, name=account.name)


class DataThroughResponse(BaseModel):
    """How far the data goes, of the Accounts shown that have something to
    file. A closed one is waited for by nobody."""

    day: date | None = Field(
        description=(
            "The last day every one of them is reconciled through. Null when "
            "one has nothing booked, or none has anything to file."
        )
    )
    behind: list[NamedAccountResponse] = Field(
        description=(
            "Those whose statements end there while another's go further; "
            "with a null day, those with nothing booked."
        )
    )

    @classmethod
    def of(cls, through, /) -> DataThroughResponse:
        return cls(
            day=through.day,
            behind=[NamedAccountResponse.of(each) for each in through.behind],
        )


class PeriodResponse(SpanResponse):
    scale: Scale
    previous: date | None = Field(
        description=(
            "The `day` to ask for to see the period before; null in the one "
            "the User files from."
        ),
    )
    next: date | None = Field(
        description=(
            "The `day` to ask for to see the period after; null in the "
            "current one."
        ),
    )


class ColumnResponse(SpanResponse):
    """A month of the year, a week of the month or a day of the week. Its
    first day as `day` opens it at the next scale."""

    has_data: bool = Field(
        description=(
            "Whether there is anything to say about these days. False before "
            'the Filing Start, for days to come, and past "data through" '
            "unless there is money all the same: empty, which is not zero."
        ),
    )


class LineResponse(BaseModel):
    """One row of figures, one per column."""

    figures: list[Decimal | None] = Field(
        description=(
            "In the order of the columns; null in one without data, and where "
            'this row has no money past "data through".'
        )
    )
    total: Decimal | None = Field(
        description="Of the whole period; null when every figure is."
    )

    @staticmethod
    def values(line) -> dict:
        """The fields of a `Line`, for this shape and those that extend it."""
        return {"figures": list(line.figures), "total": line.total}

    @classmethod
    def of(cls, line, /) -> LineResponse:
        return cls(**cls.values(line))


class CategoryLineResponse(LineResponse):
    category_id: UUID
    name: str


class GroupLineResponse(LineResponse):
    """A Category Group and its Categories of one Kind."""

    group_id: UUID | None = Field(
        description="Null for the Categories in no group, which come last."
    )
    name: str | None
    categories: list[CategoryLineResponse]


class KindLinesResponse(LineResponse):
    """All the Categories of one Kind: their total and, in the owner's order,
    their groups."""

    groups: list[GroupLineResponse]

    @classmethod
    def of(cls, kind, /) -> KindLinesResponse:
        return cls(
            **cls.values(kind.line),
            groups=[
                GroupLineResponse(
                    **cls.values(rows.line),
                    group_id=rows.group.id if rows.group else None,
                    name=rows.group.name if rows.group else None,
                    categories=[
                        CategoryLineResponse(
                            **cls.values(row.line),
                            category_id=row.category.id,
                            name=row.category.name,
                        )
                        for row in rows.categories
                    ],
                )
                for rows in kind.groups
            ],
        )


class NotFiledResponse(BaseModel):
    """Money without a Category, in no total. Both are positive."""

    money_in: LineResponse
    money_out: LineResponse


class WhatIsLeftResponse(BaseModel):
    """What the whole period comes to. The figures are null in a period
    without data."""

    net_income: Decimal | None = Field(
        description="Income less spending. What was put aside is part of it."
    )
    savings_rate: Decimal | None = Field(
        description=(
            "Net Income as a share of income: 0.25 is a quarter, and below "
            "zero spending was above income. Null without income, and for a "
            "week."
        )
    )
    from_earlier_money: Decimal | None = Field(
        description=(
            "The part of the savings that was more than Net Income, so came "
            "from money the User already had. Null when there is none."
        )
    )
    provisional: bool = Field(
        description=(
            "Whether money of this period has no Category yet, so is in no "
            "total."
        )
    )

    @classmethod
    def of(cls, left, /) -> WhatIsLeftResponse:
        return cls(
            net_income=left.net_income,
            savings_rate=left.savings_rate,
            from_earlier_money=left.from_earlier_money,
            provisional=left.provisional,
        )


class StatisticsResponse(BaseModel):
    period: PeriodResponse
    columns: list[ColumnResponse]
    currency: Currency | None = Field(
        description="What every figure is in; null for a User with no Account."
    )
    currencies: list[Currency] = Field(
        description="Those of the User's Accounts, to choose from."
    )
    anything_filed: bool = Field(
        description=(
            "Whether any money that counts has a Category, in any period and "
            "currency. While false there is nothing to show."
        ),
    )
    spending: KindLinesResponse = Field(
        description=(
            "Money out is positive; refunds larger than the purchases make a "
            "negative figure."
        ),
    )
    income: KindLinesResponse = Field(
        description=(
            "Money in is positive. The total has the interest too, which is "
            "in none of the groups."
        ),
    )
    interest: LineResponse = Field(
        description="Income without a Category: it is never filed."
    )
    savings: KindLinesResponse = Field(
        description=(
            "What was put aside; below zero when more was taken back. Neither "
            "spending nor income."
        ),
    )
    not_filed: NotFiledResponse
    what_is_left: WhatIsLeftResponse
    data_through: DataThroughResponse

    @classmethod
    def of(cls, statistics) -> StatisticsResponse:
        """Build from the service's `Statistics`."""
        figures = statistics.figures
        return cls(
            period=PeriodResponse(
                first=figures.period.first,
                last=figures.period.last,
                scale=figures.period.scale,
                previous=statistics.previous,
                next=statistics.next,
            ),
            columns=[
                ColumnResponse(
                    first=column.span.first,
                    last=column.span.last,
                    has_data=column.has_data,
                )
                for column in figures.columns
            ],
            currency=statistics.currency,
            currencies=statistics.currencies,
            anything_filed=statistics.anything_filed,
            spending=KindLinesResponse.of(figures.spending),
            income=KindLinesResponse.of(figures.income),
            interest=LineResponse.of(figures.interest),
            savings=KindLinesResponse.of(figures.savings),
            not_filed=NotFiledResponse(
                money_in=LineResponse.of(figures.not_filed.money_in),
                money_out=LineResponse.of(figures.not_filed.money_out),
            ),
            what_is_left=WhatIsLeftResponse.of(figures.what_is_left),
            data_through=DataThroughResponse.of(statistics.data_through),
        )


class LeftOutMonthResponse(SpanResponse):
    """A month that is over and not full."""

    reason: LeftOutReason
    accounts: list[NamedAccountResponse] = Field(
        description="Those it is because of."
    )


class DifferenceResponse(BaseModel):
    """A figure of the month against what is usual, signed as in the table."""

    amount: Decimal
    usual: Decimal
    difference: Decimal = Field(description="`amount` less `usual`.")

    @staticmethod
    def values(difference) -> dict:
        """The fields of a `Difference`, for this shape and those that extend
        it."""
        return {
            "amount": difference.amount,
            "usual": difference.usual,
            "difference": difference.difference,
        }


class CategoryChangeResponse(DifferenceResponse):
    category_id: UUID
    name: str
    kind: CategoryKind


class PaceDayResponse(BaseModel):
    """Spending from the 1st of the month through a day."""

    day: date
    spent: Decimal
    usual: Decimal = Field(
        description=(
            "By the same day of the months compared with; the median of "
            "theirs for a Typical Month."
        )
    )


class ComparisonResponse(BaseModel):
    """One month against what is usual."""

    month: SpanResponse
    currency: Currency | None = Field(
        description="What every figure is in; null for a User with no Account."
    )
    compared_to: ComparedTo = Field(
        description=(
            "`typical_month`: the median of the other full months, once there "
            "are three; until then `previous_month`. `nothing` when there is "
            "none either, or the data does not reach this month."
        )
    )
    compared_with: list[SpanResponse] = Field(
        description="The months that say what is usual."
    )
    waits_for_data: bool = Field(
        description=(
            "With `nothing`: whether that is only because the data does not "
            "reach this month yet, and there are months to compare it with."
        )
    )
    through: date | None = Field(
        description=(
            "The last day compared, here and as many days into the other "
            "months. The month's own last day when it is over; null when "
            "compared to nothing."
        )
    )
    full_months: list[SpanResponse] = Field(
        description="Those there are to compare it with: never this month."
    )
    left_out: list[LeftOutMonthResponse] = Field(
        description=(
            "The months that are over and not full, with the reason. The "
            "current month is in neither list."
        )
    )
    spending: DifferenceResponse | None = Field(
        description=(
            "All of the spending. Its usual is the median of the totals, not "
            "the sum of the Categories'. Null when compared to nothing."
        )
    )
    pace: list[PaceDayResponse] = Field(
        description=(
            "How spending got there, day by day: from the 1st to `through`, "
            "where it is the figures of `spending`. A shorter month stays at "
            "its end; the last day of a month that is over has the whole of "
            "a longer one. Empty when compared to nothing."
        )
    )
    changes: list[CategoryChangeResponse] = Field(
        description=(
            "The Categories, of every Kind, that differ from usual: the "
            "largest difference first."
        )
    )

    @classmethod
    def of(cls, answer, /) -> ComparisonResponse:
        """Build from the service's `MonthComparison`."""
        comparison = answer.comparison
        return cls(
            month=SpanResponse.of(comparison.month),
            currency=answer.currency,
            compared_to=comparison.compared_to,
            compared_with=[
                SpanResponse.of(each) for each in comparison.compared_with
            ],
            waits_for_data=comparison.waits_for_data,
            through=comparison.through,
            full_months=[
                SpanResponse.of(each) for each in comparison.full_months
            ],
            left_out=[
                LeftOutMonthResponse(
                    first=each.month.first,
                    last=each.month.last,
                    reason=each.reason,
                    accounts=[
                        NamedAccountResponse.of(account)
                        for account in each.accounts
                    ],
                )
                for each in comparison.left_out
            ],
            spending=(
                DifferenceResponse(
                    **DifferenceResponse.values(comparison.spending)
                )
                if comparison.spending
                else None
            ),
            pace=[
                PaceDayResponse(
                    day=each.day, spent=each.spent, usual=each.usual
                )
                for each in comparison.pace
            ],
            changes=[
                CategoryChangeResponse(
                    **DifferenceResponse.values(each.difference),
                    category_id=each.category.id,
                    name=each.category.name,
                    kind=each.category.kind,
                )
                for each in comparison.changes
            ],
        )


class StatisticsEntryResponse(BaseModel):
    """One piece of the money behind a figure."""

    kind: EntryKind = Field(
        description=(
            "A `transaction`, whole; a `purchase` its transfers were split "
            "into; the `remainder`, what these have not accounted for yet; or "
            "the `part` of a payment that covers several months."
        )
    )
    day: date = Field(
        description=(
            "The day it counts on; for a `part`, the last of its days in the "
            "figure."
        )
    )
    amount: Decimal = Field(
        description=(
            "What it adds to the figure, the fee included, with the sign the "
            "figure has: the entries add up to it."
        )
    )
    whole: Decimal | None = Field(
        description=(
            "Of a `part` alone: the whole payment, with the same sign. The "
            "months it covers are in the Transaction's `spread`."
        )
    )
    transaction: TransactionResponse = Field(
        description=(
            "The Transaction it is in: for a `purchase` and a `remainder` the "
            "earliest transfer of their Reimbursement."
        )
    )
    purchase: PurchaseResponse | None = Field(
        description="Of a `purchase` alone."
    )

    @classmethod
    def of(cls, entry, /) -> StatisticsEntryResponse:
        """Build from the service's `EntryView`."""
        return cls(
            kind=entry.money.kind,
            day=entry.money.day,
            amount=entry.amount,
            whole=entry.whole,
            transaction=TransactionResponse.model_validate(entry.transaction),
            purchase=(
                PurchaseResponse.model_validate(entry.purchase)
                if entry.purchase
                else None
            ),
        )
