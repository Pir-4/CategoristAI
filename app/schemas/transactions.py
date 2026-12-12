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
    category_id: UUID | None = None
    status: TransactionStatus | None = None
    merchant: str | None = None
