from datetime import date
from uuid import UUID

import structlog
from fastapi import Depends, Query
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
from app.services.balance_service import (
    get_account_balance,
    reconciliation_history,
)
from app.services.account_service import (
    create_account as svc_create_account,
)
from app.services.account_service import (
    get_accounts as svc_get_accounts,
)
from app.services.account_service import (
    update_account as svc_update_account,
)

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.post("")
async def create_account(
    account: AccountCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AccountResponse:
    new_account = await svc_create_account(
        session=session, data=account, user=user
    )
    return AccountResponse.model_validate(new_account)


@router.get("")
async def get_accounts(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[AccountResponse]:
    accounts = await svc_get_accounts(session=session, user=user)
    return [AccountResponse.model_validate(a) for a in accounts]


@router.patch("/{account_id}")
async def update_account(
    account_id: UUID,
    data: AccountUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AccountResponse:
    structlog.contextvars.bind_contextvars(account_id=str(account_id))
    account = await svc_update_account(
        account_id, data=data, session=session, user=user
    )
    return AccountResponse.model_validate(account)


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
