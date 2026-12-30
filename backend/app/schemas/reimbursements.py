import datetime as dt
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core import Currency
from app.schemas.partial_update import PartialUpdate
from app.schemas.text import Storable
from app.schemas.transactions import TransactionResponse

# Bounded by the columns: note and description String(200), merchant
# String(150) as on a Transaction.
ReimbursementNote = Annotated[
    str, Storable, Field(min_length=1, max_length=200)
]
PurchaseMerchant = Annotated[str, Storable, Field(min_length=1, max_length=150)]
PurchaseDescription = Annotated[
    str, Storable, Field(min_length=1, max_length=200)
]
PurchaseAmount = Annotated[
    Decimal,
    Field(
        gt=0,
        max_digits=12,
        decimal_places=2,
        description=(
            "A positive cost, in the Reimbursement's currency, at the amount "
            "actually paid back."
        ),
    ),
]


class ReimbursementTransferAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transaction_id: UUID


class PurchaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: PurchaseAmount
    category_id: UUID = Field(description="One of your active Categories.")
    # Module-qualified: a field named `date` would shadow the type.
    date: dt.date | None = Field(
        default=None,
        description=(
            "The day the purchase counts on in its Category. Left out, the "
            "day the earliest of the transfers was made."
        ),
    )
    merchant: PurchaseMerchant | None = None
    description: PurchaseDescription | None = None


class ReimbursementCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transfer_ids: list[UUID] = Field(
        min_length=1,
        description="Your outgoing external transfers that paid someone back.",
    )
    note: ReimbursementNote | None = None
    purchases: list[PurchaseCreate] = Field(
        default=[],
        description=(
            "The first purchases, created together with the Reimbursement: "
            "if one is refused, there is no Reimbursement either."
        ),
    )


class PurchaseUpdate(PartialUpdate):
    """A partial update. A field left out stays as it is.

    `merchant` and `description` are optional, so an explicit `null` clears
    them; `amount`, `category_id` and `date` always hold a value, so `null`
    there changes nothing, as on the other update endpoints.
    """

    model_config = ConfigDict(extra="forbid")

    amount: PurchaseAmount | None = None
    category_id: UUID | None = None
    date: dt.date | None = None
    merchant: PurchaseMerchant | None = None
    description: PurchaseDescription | None = None

    clearable = frozenset({"merchant", "description"})


class PurchaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    amount: Decimal
    category_id: UUID
    date: dt.date
    merchant: str | None
    description: str | None


class ReimbursementResponse(BaseModel):
    """One Reimbursement with its transfers, its purchases and the totals
    derived from them. Nothing here but the note is stored on the group."""

    id: UUID
    note: str | None
    created_at: dt.datetime
    currency: Currency = Field(
        description="The transfers' currency, which the purchases are in."
    )
    transfers: list[TransactionResponse]
    purchases: list[PurchaseResponse]
    transfers_total: Decimal = Field(
        description="What the transfers paid back, as a positive amount."
    )
    purchases_total: Decimal
    remainder: Decimal = Field(
        description="Paid back but not yet accounted for by a purchase."
    )
    settled: bool = Field(
        description=(
            "The purchases add up exactly to the transfers. While false, "
            "the transfers count as uncategorised."
        )
    )

    @classmethod
    def of(cls, view) -> ReimbursementResponse:
        """Build from a `ReimbursementView`: every endpoint answers in this
        shape, so the mapping is written once."""
        return cls(
            id=view.reimbursement.id,
            note=view.reimbursement.note,
            created_at=view.reimbursement.created_at,
            currency=view.currency,
            transfers=[
                TransactionResponse.model_validate(t) for t in view.transfers
            ],
            purchases=[
                PurchaseResponse.model_validate(p) for p in view.purchases
            ],
            transfers_total=view.settlement.transferred,
            purchases_total=view.settlement.purchased,
            remainder=view.settlement.remainder,
            settled=view.settlement.settled,
        )
