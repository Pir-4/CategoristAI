from typing import Literal
from uuid import UUID

import structlog
from fastapi import Depends, Query
from fastapi.routing import APIRouter

from app.api.dependencies import get_current_user
from app.core import AsyncSession, TransactionStatus, get_session
from app.models import User
from app.schemas import TransactionResponse, TransactionUpdate
from app.services import transaction_service

router = APIRouter(prefix="/transactions", tags=["transactions"])


@router.get("")
async def get_transactions(
    status: Literal[TransactionStatus.UNCATEGORIZED] | None = Query(
        default=None,
        description=(
            "uncategorized for what still needs filing: a fileable type, "
            "confirmed, not reverted, no Category, not in a settled "
            "Reimbursement, and not made before its Account's Filing Start. "
            "Left out, everything."
        ),
    ),
    account_id: UUID | None = Query(
        default=None, description="Only this Account's Transactions."
    ),
    category_id: UUID | None = Query(
        default=None,
        description="Only those filed under this Category, archived or not.",
    ),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[TransactionResponse]:
    """Your transactions, the last payment made first, whenever the bank
    booked it."""
    if account_id is not None:
        structlog.contextvars.bind_contextvars(account_id=str(account_id))
    if category_id is not None:
        structlog.contextvars.bind_contextvars(category_id=str(category_id))
    transactions = await transaction_service.get_transactions(
        session,
        user,
        uncategorised=status is TransactionStatus.UNCATEGORIZED,
        account_id=account_id,
        category_id=category_id,
    )
    return [TransactionResponse.model_validate(t) for t in transactions]


@router.patch("/{transaction_id}")
async def update_transaction(
    transaction_id: UUID,
    data: TransactionUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TransactionResponse:
    transaction = await transaction_service.update_transaction(
        session, user, transaction_id, data
    )
    return TransactionResponse.model_validate(transaction)
