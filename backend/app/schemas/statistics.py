from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core import CategoryKind, Currency, EntryKind, Scale, StatisticsRow
from app.schemas.reimbursements import PurchaseResponse
from app.schemas.transactions import TransactionResponse


class StatisticsSwitches(BaseModel):
    """What the whole page is narrowed to: a currency, and what the User
    switched off. The query of every part of it extends this one, so that no
    two of them disagree.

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


class StatisticsQuery(StatisticsSwitches):
    """What the page is asked for."""

    scale: Scale = Field(
        default=Scale.YEAR,
        description=(
            "How long a period: a year by months, a month by weeks or a week "
            "by days."
        ),
    )
    day: date | None = Field(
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


class SpanResponse(BaseModel):
    """Whole days, both ends included."""

    first: date
    last: date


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
            "the Filing Start and for days to come: empty, which is not zero."
        ),
    )


class LineResponse(BaseModel):
    """One row of figures, one per column."""

    figures: list[Decimal | None] = Field(
        description="In the order of the columns; null in one without data."
    )
    total: Decimal | None = Field(
        description="Of the whole period; null when no column has data."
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
        )


class StatisticsEntryResponse(BaseModel):
    """One piece of the money behind a figure."""

    kind: EntryKind = Field(
        description=(
            "A `transaction`, whole; a `purchase` its transfers were split "
            "into; or the `remainder`, what these have not accounted for yet."
        )
    )
    day: date = Field(description="The day it counts on.")
    amount: Decimal = Field(
        description=(
            "What it adds to the figure, the fee included, with the sign the "
            "figure has: the entries add up to it."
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
            transaction=TransactionResponse.model_validate(entry.transaction),
            purchase=(
                PurchaseResponse.model_validate(entry.purchase)
                if entry.purchase
                else None
            ),
        )
