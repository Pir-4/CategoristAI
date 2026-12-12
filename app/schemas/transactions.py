from decimal import Decimal
from uuid import UUID
from datetime import datetime

from pydantic import BaseModel, ConfigDict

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

    `amount` and `fee` are editable because correcting them is the entire
    point of a draft: the owner compares the figure the import produced
    against their banking app, fixes the rows the parser got wrong, and
    repeats until the two agree. Without them the compare-and-fix loop
    cannot converge.

    The dates and the Bank State are deliberately not editable. Both come
    from the bank rather than from a parsing decision, and both change the
    order of the balance chain the Reported Balance is checked against -
    an import bug is not fixed by moving a row to a different day.
    """

    category_id: UUID | None = None
    status: TransactionStatus | None = None
    merchant: str | None = None
    amount: Decimal | None = None
    fee: Decimal | None = None
