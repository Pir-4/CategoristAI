from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core import BatchStatus, MissingPaymentAnswer

from .balances import StatedBalance
from .transactions import TransactionResponse
from .upload import UploadReport


class DivergenceReport(BaseModel):
    """The first row where our figure and the bank's stop agreeing.

    Carries where the row came from, not only its internal id: the point is
    that the owner can open their statement and look at it.
    """

    transaction_id: UUID
    row_number: int | None = Field(
        default=None,
        description=(
            "Position in this batch's file, counting data rows from 1. "
            "Absent when the row was imported before this batch."
        ),
    )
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

    @classmethod
    def of(cls, found, batch_id: UUID) -> DivergenceReport:
        """Build from a `Divergence`, naming the row the owner has to go and
        look at.

        A row number points into this batch's file, so only a row of this
        batch has one; for an older one the archived statement row is what
        locates it instead.
        """
        transaction = found.transaction
        return cls(
            transaction_id=transaction.id,
            row_number=(
                transaction.statement_position
                if transaction.batch_id == batch_id
                else None
            ),
            merchant=transaction.merchant,
            completed_date=transaction.completed_date,
            amount=transaction.amount,
            computed=found.computed,
            reported=found.reported,
            difference=found.difference,
            row=transaction.raw_data or None,
        )


class DraftBalance(BaseModel):
    """The figures a Draft produces, and how they compare to the bank's."""

    booked: Decimal
    available: Decimal
    computed_through: date | None = None
    reported_booked: Decimal | None = Field(
        default=None,
        description=(
            "The Reported Balance beside the last settled row - the reference "
            "`booked` is checked against. Absent when that row has none, as "
            "in a vault's own export."
        ),
    )
    booked_difference: Decimal | None = Field(
        default=None,
        description="booked - reported_booked, when there is a reference.",
    )
    divergence: DivergenceReport | None = None

    @classmethod
    def of(cls, view) -> DraftBalance:
        """Build from a `BatchView`: an upload and a Batch read again answer
        with the same figures."""
        reading = view.reading
        found = reading.divergence
        return cls(
            booked=reading.figures.booked,
            available=reading.figures.available,
            computed_through=reading.figures.computed_through,
            reported_booked=reading.reported_booked,
            booked_difference=reading.booked_difference,
            divergence=(
                None
                if found is None
                else DivergenceReport.of(found, view.batch.id)
            ),
        )


class BatchPeriod(BaseModel):
    """The days a batch's own rows were completed on, first to last."""

    first_day: date
    last_day: date

    @classmethod
    def of(cls, period: tuple[date, date]) -> BatchPeriod:
        first_day, last_day = period
        return cls(first_day=first_day, last_day=last_day)


class BatchResponse(BaseModel):
    """An Upload Batch and what it is currently worth."""

    batch_id: UUID
    account_id: UUID
    status: BatchStatus
    filename: str | None = None
    created_at: datetime
    confirmed_at: datetime | None = None
    period: BatchPeriod | None = Field(
        default=None,
        description=(
            "What the statement covers, taken from the rows this batch "
            "added or updated. Absent when there are none: every row was "
            "already known."
        ),
    )
    balance: DraftBalance
    report: UploadReport | None = Field(
        default=None,
        description=(
            "What the upload reported about the file's rows. Absent for a "
            "batch uploaded before reports were kept."
        ),
    )

    @classmethod
    def of(cls, view) -> BatchResponse:
        """Build from a `BatchView`."""
        batch = view.batch
        period = view.period
        return cls(
            batch_id=batch.id,
            account_id=batch.account_id,
            status=batch.status,
            filename=batch.filename,
            created_at=batch.created_at,
            confirmed_at=batch.confirmed_at,
            period=None if period is None else BatchPeriod.of(period),
            balance=DraftBalance.of(view),
            report=view.report,
        )


class BatchTransactionResponse(TransactionResponse):
    """A row of a batch, and where the owner finds it in the file."""

    row_number: int | None = Field(
        validation_alias="statement_position",
        description=(
            "Position in the batch's file, counting data rows from 1. "
            "Absent for a row imported before positions were kept."
        ),
    )
    was_pending: bool = Field(
        default=False,
        description=(
            "The account already held this payment, not booked: the batch "
            "does not add it but says what became of it. In a draft the row "
            "is shown as confirming will leave it."
        ),
    )
    pending_merchant: str | None = Field(
        default=None,
        description=(
            "The name the payment had while it was pending, when the bank "
            "has changed it since."
        ),
    )

    @classmethod
    def of(cls, row) -> BatchTransactionResponse:
        """Build from a `BatchRow`."""
        response = cls.model_validate(row.transaction)
        return response.model_copy(
            update={
                "row_number": row.row_number,
                "was_pending": row.was_pending,
                "pending_merchant": row.pending_merchant,
            }
        )


class MissingPaymentResponse(BaseModel):
    """A pending payment the statement covers and does not have, and what the
    owner says became of it."""

    model_config = ConfigDict(from_attributes=True)

    transaction: TransactionResponse
    answer: MissingPaymentAnswer
    same_as_id: UUID | None
    candidates: list[TransactionResponse] = Field(
        description="The Transactions it may be, the likeliest first."
    )


class AnswerMissingPayment(BaseModel):
    """What became of a missing payment."""

    model_config = ConfigDict(extra="forbid")

    answer: MissingPaymentAnswer
    same_as_id: UUID | None = Field(
        default=None,
        description=(
            "One of the payment's `candidates`: the Transaction it is. Goes "
            "with the answer `same_payment`, and with no other."
        ),
    )

    @model_validator(mode="after")
    def _names_the_same_payment(self) -> AnswerMissingPayment:
        is_same = self.answer is MissingPaymentAnswer.SAME_PAYMENT
        if is_same != (self.same_as_id is not None):
            raise ValueError(
                "same_as_id goes with same_payment, and only with it"
            )
        return self


class UploadResult(UploadReport):
    """Result of one CSV upload, which lands as a Draft rather than history.

    `transactions` holds only the rows newly written to the database, so its
    length equals `counters.saved`, not `counters.total_rows`.

    `balance` is what the account *would* be worth once this batch is
    confirmed - the figure to compare against a banking app before deciding.
    Nothing here counts towards the account's confirmed balance until the
    batch is confirmed.
    """

    upload_id: str
    account_id: UUID
    batch_id: UUID
    batch_status: BatchStatus
    balance: DraftBalance
    transactions: list[TransactionResponse]


class ConfirmBatchRequest(BaseModel):
    """Confirming is reconciling: the figure the owner read in their app."""

    model_config = ConfigDict(extra="forbid")

    available_balance: StatedBalance = Field(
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
