from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)

from app.core import (
    BankState,
    TransactionStatus,
    TransactionType,
)
from app.schemas.partial_update import PartialUpdate
from app.schemas.text import Storable

# Bounded by the column, String(200), once the spaces around it are gone.
# Blank text says nothing, so it is no Note: the same as an explicit null.
TransactionNote = Annotated[
    Annotated[
        str,
        StringConstraints(strip_whitespace=True, max_length=200),
        Storable,
    ]
    | None,
    AfterValidator(lambda note: note or None),
]


def _first_day(month: date) -> date:
    return month.replace(day=1)


class SpreadUpdate(BaseModel):
    """The months a payment covers, sent whole: it replaces what was said
    before, the first month included."""

    model_config = ConfigDict(extra="forbid")

    months: int = Field(ge=2, le=60)
    # Limited to years that can be meant: a slip in the year would put the
    # payment where nobody looks, or its last month past the last date there is.
    first_month: (
        Annotated[
            date,
            Field(ge=date(2000, 1, 1), lt=date(2100, 1, 1)),
            AfterValidator(_first_day),
        ]
        | None
    ) = Field(
        default=None,
        description=(
            "The first of them, by any of its days. Left out or null, the "
            "month the payment was made in."
        ),
    )


class SpreadResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    months: int
    first_month: date = Field(description="The first day of that month.")


class TransactionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    account_id: UUID
    batch_id: UUID | None
    start_date: datetime
    completed_date: datetime
    amount: Decimal
    fee: Decimal
    merchant: str | None
    category_id: UUID | None
    reimbursement_id: UUID | None
    # Two independent facts, returned side by side on purpose: `bank_state`
    # is what the money did, `status` is where we are in categorising it. A
    # reverted transaction can be categorised.
    bank_state: BankState
    status: TransactionStatus
    reported_balance: Decimal | None
    transaction_type: TransactionType
    note: str | None
    spread: SpreadResponse | None = Field(
        description=(
            "The months this payment covers, if you said it covers several. "
            "Only one with a Category does."
        )
    )
    created_at: datetime


class TransactionUpdate(PartialUpdate):
    """What the owner may correct on a transaction, draft or confirmed.

    A partial update: a field left out stays as it is. `null` means
    different things per field, by what the column can hold: `category_id`,
    `note` and `spread` are optional, so an explicit `null` clears them;
    `merchant`, `amount` and `fee` always hold a value, so `null` there
    changes nothing, as on the other update endpoints.

    `amount` and `fee` are editable because correcting them is the entire
    point of a draft: the owner compares the figure the import produced
    against their banking app, fixes the rows the parser got wrong, and
    repeats until the two agree. Without them the compare-and-fix loop
    cannot converge.

    The dates and the Bank State are deliberately not editable. Both come
    from the bank rather than from a parsing decision, and both change the
    order of the balance chain the Reported Balance is checked against -
    an import bug is not fixed by moving a row to a different day.

    `status` is not here at all: it follows from the Category, set by the
    service, so it can never say "categorised" over an empty Category.
    Unknown fields are refused rather than ignored, so a client still
    sending `status` is told instead of believing it was written.
    """

    model_config = ConfigDict(extra="forbid")

    category_id: UUID | None = Field(
        default=None,
        description=(
            "One of your active Categories, or null to clear it. Left out, "
            "the Category stays as it is."
        ),
    )
    merchant: Annotated[str, Storable] | None = None
    amount: Decimal | None = None
    fee: Decimal | None = None
    note: TransactionNote = Field(
        default=None,
        description=(
            "Your own words on the Transaction, whatever its type. null or "
            "blank text clears it. Left out, it stays as it is."
        ),
    )

    spread: SpreadUpdate | None = Field(
        default=None,
        description=(
            "The months this payment covers. Refused without a Category; "
            "clearing the Category clears it. null takes it back. Left out, "
            "it stays as it is."
        ),
    )

    clearable = frozenset({"category_id", "note", "spread"})
