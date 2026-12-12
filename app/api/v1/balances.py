from datetime import date
from uuid import UUID

import structlog
from fastapi import Depends, Query
from fastapi.routing import APIRouter

from app.api.dependencies import get_current_user
from app.core import AsyncSession, get_session
from app.models import User
from app.schemas import BalanceResponse, TotalBalanceResponse
from app.services.balance_service import get_total_balance

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/balances", tags=["balances"])


@router.get("")
async def get_total(
    account_id: list[UUID] = Query(
        description="Repeat for each account to include in the total."
    ),
    as_of: date | None = Query(default=None),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> TotalBalanceResponse:
    """Add several accounts up.

    Refused, never converted, when they do not all share one currency: a
    number that adds pounds to euros is worse than no number at all.
    """
    logger.info("balance.total.requested", accounts=len(account_id))
    total = await get_total_balance(session, user, account_id, as_of=as_of)
    return TotalBalanceResponse(
        currency=total.currency,
        booked=total.booked,
        available=total.available,
        computed_through=total.computed_through,
        # Which accounts the figure is made of. A caller that passed a list
        # of ids cannot otherwise tell what the one number covers - and with
        # duplicate ids collapsed, cannot tell that either.
        accounts=[BalanceResponse.of(b) for b in total.accounts],
    )
