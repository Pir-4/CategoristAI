from datetime import date
from uuid import UUID

import structlog
from fastapi import Depends, Query, Response, status
from fastapi.routing import APIRouter

from app.api.dependencies import get_current_user
from app.core import AsyncSession, get_session
from app.models import User
from app.schemas import (
    AccountCreate,
    AccountResponse,
    AccountUpdate,
    BalanceResponse,
    ReconciliationResponse,
)
from app.services import account_service, ownership
from app.services.balance_service import (
    get_account_balance,
    reconciliation_history,
)

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.post("")
async def create_account(
    account: AccountCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AccountResponse:
    new_account = await account_service.create_account(session, user, account)
    return AccountResponse.model_validate(new_account)


@router.get("")
async def get_accounts(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[AccountResponse]:
    """Every account, closed ones included (`is_active: false`), by name
    regardless of case, then oldest first."""
    accounts = await ownership.owned_accounts(session, user)
    return [AccountResponse.model_validate(a) for a in accounts]


@router.patch("/{account_id}")
async def update_account(
    account_id: UUID,
    data: AccountUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AccountResponse:
    structlog.contextvars.bind_contextvars(account_id=str(account_id))
    account = await account_service.update_account(
        session, user, account_id, data
    )
    return AccountResponse.model_validate(account)


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    account_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Undo an account created by mistake, its Opening Balance included.
    Refused once a statement was uploaded to it: close it instead."""
    structlog.contextvars.bind_contextvars(account_id=str(account_id))
    await account_service.delete_account(session, user, account_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{account_id}/balance")
async def get_balance(
    account_id: UUID,
    as_of: date | None = Query(
        default=None,
        description=(
            "End of this day. Everything completed on it counts, everything "
            "after it does not. Day granularity because the savings export "
            "carries no time of day."
        ),
    ),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> BalanceResponse:
    """What this account is confirmed to be worth. Draft rows are excluded."""
    structlog.contextvars.bind_contextvars(account_id=str(account_id))
    balance = await get_account_balance(session, user, account_id, as_of=as_of)
    return BalanceResponse.of(balance)


@router.get("/{account_id}/reconciliations")
async def get_reconciliations(
    account_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[ReconciliationResponse]:
    """How long this account has been agreeing with the bank, newest first."""
    structlog.contextvars.bind_contextvars(account_id=str(account_id))
    records = await reconciliation_history(session, user, account_id)
    return [ReconciliationResponse.model_validate(r) for r in records]
