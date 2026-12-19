from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core import (
    BankState,
    TransactionStatus,
    TransactionType,
)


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
    created_at: datetime


class TransactionUpdate(BaseModel):
    """What the owner may correct on a transaction, draft or confirmed.

    A partial update: a field left out stays as it is. `null` means
    different things per field, by what the column can hold: `category_id`
    is optional, so an explicit `null` clears the Category; `merchant`,
    `amount` and `fee` always hold a value, so `null` there changes nothing,
    as on the other update endpoints.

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
    merchant: str | None = None
    amount: Decimal | None = None
    fee: Decimal | None = None

    def changes(self) -> dict[str, Any]:
        """The fields to write: those sent, minus a `null` on a field that
        cannot hold one. Decided by what was sent (`model_fields_set`), not
        by `exclude_none`, which cannot tell "clear it" from "leave it"."""
        sent = self.model_dump(exclude_unset=True)
        return {
            key: value
            for key, value in sent.items()
            if value is not None or key == "category_id"
        }
