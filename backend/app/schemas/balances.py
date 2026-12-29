from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field

from app.core import Currency

# A Balance the owner states: an Opening Balance, or the figure their banking
# app shows. Bounded by the columns, Numeric(12, 2). Signed: an account can be
# overdrawn.
StatedBalance = Annotated[Decimal, Field(max_digits=12, decimal_places=2)]


class BalanceResponse(BaseModel):
    """What one account is worth, in the two senses that differ legitimately.

    `booked` and `available` are both returned because a pending card payment
    makes them differ for a perfectly good reason - returning one figure would
    make that look like a discrepancy.
    """

    account_id: UUID
    currency: Currency
    booked: Decimal
    available: Decimal
    computed_through: date | None = Field(
        default=None,
        description=(
            "The date these figures are computed to: the requested date when "
            "one was given, otherwise the latest date that counted."
        ),
    )
    reconciled_through: date | None = Field(
        default=None,
        description=(
            "How far this account's history has been checked against the "
            "bank. Statistics built past this date are not verified."
        ),
    )

    has_history: bool = Field(
        description=(
            "Whether anything says what this account is worth: a confirmed "
            "statement or an Opening Balance. When false the figures are "
            "zero only because nothing is known yet."
        ),
    )

    @classmethod
    def of(cls, balance) -> BalanceResponse:
        """Build from an `AccountBalance`. Every endpoint answers in the same
        shape, so the mapping is written once."""
        return cls(
            account_id=balance.account_id,
            currency=balance.currency,
            booked=balance.figures.booked,
            available=balance.figures.available,
            computed_through=balance.figures.computed_through,
            reconciled_through=balance.reconciled_through,
            has_history=balance.has_history,
        )


class TotalBalanceResponse(BaseModel):
    """Several accounts added up. Only ever accounts sharing one currency."""

    currency: Currency
    booked: Decimal
    available: Decimal
    computed_through: date | None = None
    accounts: list[BalanceResponse] = Field(default_factory=list)
