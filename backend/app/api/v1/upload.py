from uuid import UUID

import structlog
from fastapi import Depends, Request, UploadFile
from fastapi.routing import APIRouter

from app.api.dependencies import get_current_user
from app.core import AsyncSession, get_session
from app.models import User
from app.schemas import (
    AnswerMissingPayment,
    BatchResponse,
    BatchTransactionResponse,
    ConfirmBatchRequest,
    DiscardBatchResponse,
    DraftBalance,
    MissingPaymentResponse,
    ReconciliationResponse,
    TransactionResponse,
    UploadResult,
)
from app.services import upload_service

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/uploads", tags=["uploads"])


@router.post("")
async def upload_batch(
    request: Request,
    upload_file: UploadFile,
    account_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> UploadResult:
    """Take a statement in as a Draft. Nothing becomes history here."""
    structlog.contextvars.bind_contextvars(account_id=str(account_id))
    logger.info(
        "upload.received",
        filename=upload_file.filename,
        content_type=upload_file.content_type,
        size_bytes=upload_file.size,
    )

    draft = await upload_service.create_draft(
        session, user, account_id, upload_file
    )

    return UploadResult(
        upload_id=getattr(request.state, "request_id", ""),
        account_id=draft.view.account.id,
        batch_id=draft.view.batch.id,
        batch_status=draft.view.batch.status,
        balance=DraftBalance.of(draft.view),
        transactions=[
            TransactionResponse.model_validate(transaction)
            for transaction in draft.transactions
        ],
        # Field by field, so the response is the stored report and more.
        **dict(draft.report),
    )


@router.get("/{batch_id}")
async def get_batch(
    batch_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> BatchResponse:
    """Re-read a batch. The figures reflect any edit made since the upload."""
    structlog.contextvars.bind_contextvars(batch_id=str(batch_id))
    view = await upload_service.read_batch(session, user, batch_id)
    return BatchResponse.of(view)


@router.get("/{batch_id}/transactions")
async def get_batch_transactions(
    batch_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[BatchTransactionResponse]:
    """The rows this batch added or updated, the newest first."""
    structlog.contextvars.bind_contextvars(batch_id=str(batch_id))
    rows = await upload_service.read_batch_transactions(session, user, batch_id)
    return [BatchTransactionResponse.of(row) for row in rows]


@router.get("/{batch_id}/known-transactions")
async def get_known_transactions(
    batch_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[BatchTransactionResponse]:
    """The Transactions this batch's file repeats, the newest first. The
    account held them already, so the batch does not add them."""
    structlog.contextvars.bind_contextvars(batch_id=str(batch_id))
    rows = await upload_service.read_known_transactions(session, user, batch_id)
    return [BatchTransactionResponse.of(row) for row in rows]


@router.get("/{batch_id}/missing-payments")
async def get_missing_payments(
    batch_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[MissingPaymentResponse]:
    """The pending payments this draft's file should have and does not, the
    newest first. Empty once the batch is confirmed."""
    structlog.contextvars.bind_contextvars(batch_id=str(batch_id))
    views = await upload_service.read_missing_payments(session, user, batch_id)
    return [MissingPaymentResponse.model_validate(view) for view in views]


@router.put("/{batch_id}/missing-payments/{transaction_id}", status_code=204)
async def answer_missing_payment(
    batch_id: UUID,
    transaction_id: UUID,
    data: AnswerMissingPayment,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Say what became of one. The draft's balance counts the answer at once;
    the account changes when the batch is confirmed."""
    structlog.contextvars.bind_contextvars(batch_id=str(batch_id))
    await upload_service.answer_missing_payment(
        session, user, batch_id, transaction_id, data.answer, data.same_as_id
    )


@router.post("/{batch_id}/confirm")
async def confirm_batch(
    batch_id: UUID,
    data: ConfirmBatchRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ReconciliationResponse:
    """Commit the Draft and record the Reconciliation, as one action."""
    structlog.contextvars.bind_contextvars(batch_id=str(batch_id))
    reconciliation = await upload_service.confirm_draft(
        session, user, batch_id, data.available_balance
    )
    return ReconciliationResponse.model_validate(reconciliation)


@router.delete("/{batch_id}")
async def discard_batch(
    batch_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> DiscardBatchResponse:
    """Throw a Draft away, rows and all. Never happens on a timer."""
    structlog.contextvars.bind_contextvars(batch_id=str(batch_id))
    removed = await upload_service.discard_draft(session, user, batch_id)
    return DiscardBatchResponse(batch_id=batch_id, transactions_removed=removed)
