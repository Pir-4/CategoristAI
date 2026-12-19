from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core import BatchStatus


class DivergenceReport(BaseModel):
    """The first row where our figure and the bank's stop agreeing.

    Carries where the row came from, not only its internal id: the point is
    that the owner can open their statement and look at it.
    """

    transaction_id: UUID
    row_number: int | None = Field(
        default=None,
        description="Position in the uploaded file, when it was this upload.",
    )
    line_number: int | None = None
    merchant: str
    completed_date: datetime
    amount: Decimal
    computed: Decimal = Field(
        description="What we had after applying this row."
    )
    reported: Decimal = Field(description="What the bank printed beside it.")
    difference: Decimal = Field(
        description="computed - reported. The sign says which way we are off."
    )
    row: dict[str, str | None] | None = Field(
        default=None, description="The statement row exactly as it arrived."
    )


class DraftBalance(BaseModel):
    """The figures a Draft produces, and how they compare to the bank's."""

    booked: Decimal
    available: Decimal
    computed_through: date | None = None
    reported_booked: Decimal | None = Field(
        default=None,
        description=(
            "The last Reported Balance the bank gave for this account - the "
            "reference `booked` is checked against. Absent for the savings "
            "format, which supplies none."
        ),
    )
    booked_difference: Decimal | None = Field(
        default=None,
        description="booked - reported_booked, when there is a reference.",
    )
    divergence: DivergenceReport | None = None


class BatchResponse(BaseModel):
    """An Upload Batch and what it is currently worth."""

    batch_id: UUID
    account_id: UUID
    status: BatchStatus
    filename: str | None = None
    created_at: datetime
    confirmed_at: datetime | None = None
    balance: DraftBalance


class ConfirmBatchRequest(BaseModel):
    """Confirming is reconciling: the figure the owner read in their app."""

    model_config = ConfigDict(extra="forbid")

    available_balance: Decimal = Field(
        description=(
            "The balance shown in your banking app right now. This is the "
            "reference the statement cannot provide, because it does not "
            "know about payments the bank has not booked yet."
        )
    )


class ReconciliationResponse(BaseModel):
    """Immutable record of one confirmation. All four figures are kept."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    account_id: UUID
    batch_id: UUID
    computed_booked: Decimal
    reported_booked: Decimal | None
    computed_available: Decimal
    reported_available: Decimal
    booked_difference: Decimal | None
    available_difference: Decimal
    reconciled_through: datetime | None
    confirmed_at: datetime


class DiscardBatchResponse(BaseModel):
    batch_id: UUID
    transactions_removed: int
