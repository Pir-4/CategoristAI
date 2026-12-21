from uuid import UUID

import structlog
from fastapi import Depends, Query, Response, status
from fastapi.routing import APIRouter

from app.api.dependencies import get_current_user
from app.core import AsyncSession, get_session
from app.models import User
from app.schemas import (
    PurchaseCreate,
    PurchaseUpdate,
    ReimbursementCreate,
    ReimbursementResponse,
    ReimbursementTransferAdd,
)
from app.services import reimbursement_service

# Every write answers with the whole Reimbursement: a change to one piece
# moves the totals, and the client needs the new remainder to go on.
router = APIRouter(prefix="/reimbursements", tags=["reimbursements"])


def _bind(reimbursement_id: UUID) -> None:
    structlog.contextvars.bind_contextvars(
        reimbursement_id=str(reimbursement_id)
    )


@router.get("")
async def get_reimbursements(
    settled: bool | None = Query(
        default=None,
        description=(
            "true for the settled ones only, false for those with money "
            "still unaccounted for. Left out, all of them."
        ),
    ),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[ReimbursementResponse]:
    views = await reimbursement_service.list_reimbursements(
        session, user, settled=settled
    )
    return [ReimbursementResponse.of(v) for v in views]


@router.post("")
async def create_reimbursement(
    data: ReimbursementCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ReimbursementResponse:
    view = await reimbursement_service.create_reimbursement(session, user, data)
    return ReimbursementResponse.of(view)


@router.get("/{reimbursement_id}")
async def get_reimbursement(
    reimbursement_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ReimbursementResponse:
    _bind(reimbursement_id)
    view = await reimbursement_service.get_reimbursement(
        session, user, reimbursement_id
    )
    return ReimbursementResponse.of(view)


@router.delete("/{reimbursement_id}", status_code=status.HTTP_204_NO_CONTENT)
async def dissolve_reimbursement(
    reimbursement_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Delete the Reimbursement and its purchases; its transfers become
    ordinary uncategorised transfers again."""
    _bind(reimbursement_id)
    await reimbursement_service.dissolve_reimbursement(
        session, user, reimbursement_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{reimbursement_id}/transfers")
async def add_reimbursement_transfer(
    reimbursement_id: UUID,
    data: ReimbursementTransferAdd,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ReimbursementResponse:
    _bind(reimbursement_id)
    view = await reimbursement_service.add_transfer(
        session, user, reimbursement_id, data.transaction_id
    )
    return ReimbursementResponse.of(view)


@router.delete("/{reimbursement_id}/transfers/{transaction_id}")
async def remove_reimbursement_transfer(
    reimbursement_id: UUID,
    transaction_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ReimbursementResponse:
    _bind(reimbursement_id)
    view = await reimbursement_service.remove_transfer(
        session, user, reimbursement_id, transaction_id
    )
    return ReimbursementResponse.of(view)


@router.post("/{reimbursement_id}/purchases")
async def add_reimbursed_purchase(
    reimbursement_id: UUID,
    data: PurchaseCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ReimbursementResponse:
    _bind(reimbursement_id)
    view = await reimbursement_service.add_purchase(
        session, user, reimbursement_id, data
    )
    return ReimbursementResponse.of(view)


@router.patch("/{reimbursement_id}/purchases/{purchase_id}")
async def update_reimbursed_purchase(
    reimbursement_id: UUID,
    purchase_id: UUID,
    data: PurchaseUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ReimbursementResponse:
    _bind(reimbursement_id)
    view = await reimbursement_service.update_purchase(
        session, user, reimbursement_id, purchase_id, data
    )
    return ReimbursementResponse.of(view)


@router.delete("/{reimbursement_id}/purchases/{purchase_id}")
async def delete_reimbursed_purchase(
    reimbursement_id: UUID,
    purchase_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ReimbursementResponse:
    _bind(reimbursement_id)
    view = await reimbursement_service.delete_purchase(
        session, user, reimbursement_id, purchase_id
    )
    return ReimbursementResponse.of(view)
