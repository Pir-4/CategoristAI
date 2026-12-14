from uuid import UUID

import structlog
from fastapi import Depends, Request, UploadFile
from fastapi.routing import APIRouter

from app.api.dependencies import get_current_user
from app.core import AsyncSession, get_session, settings
from app.models import User
from app.schemas import (
    BatchResponse,
    ConfirmBatchRequest,
    DiscardBatchResponse,
    DivergenceReport,
    DraftBalance,
    ReconciliationResponse,
    TransactionResponse,
    UploadIssue,
    UploadResult,
)
from app.services.upload_service import (
    BatchView,
    confirm_draft,
    create_draft,
    discard_draft,
    read_batch,
)

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/uploads", tags=["uploads"])


def _cap(issues: list[UploadIssue]) -> tuple[list[UploadIssue], bool]:
    """Bound the response size: a fully broken file would otherwise echo
    every row back to the client. The logs still hold everything."""
    limit = settings.upload.max_issues_in_response
    return issues[:limit], len(issues) > limit


def _divergence(view: BatchView) -> DivergenceReport | None:
    """Name the row the owner has to go and look at.

    The row number is only known for rows this upload brought in; for an
    older one the archived statement row is what locates it instead.
    """
    found = view.reading.divergence
    if found is None:
        return None

    transaction = found.transaction
    row = view.row_locations.get(transaction.id)
    return DivergenceReport(
        transaction_id=transaction.id,
        row_number=row.number if row else None,
        line_number=row.line if row else None,
        merchant=transaction.merchant,
        completed_date=transaction.completed_date,
        amount=transaction.amount,
        computed=found.computed,
        reported=found.reported,
        difference=found.difference,
        row=transaction.raw_data or None,
    )


def _balance(view: BatchView) -> DraftBalance:
    reading = view.reading
    return DraftBalance(
        booked=reading.figures.booked,
        available=reading.figures.available,
        computed_through=reading.figures.computed_through,
        reported_booked=reading.reported_booked,
        booked_difference=reading.booked_difference,
        divergence=_divergence(view),
    )


def _batch_response(view: BatchView) -> BatchResponse:
    return BatchResponse(
        batch_id=view.batch.id,
        account_id=view.batch.account_id,
        status=view.batch.status,
        filename=view.batch.filename,
        created_at=view.batch.created_at,
        confirmed_at=view.batch.confirmed_at,
        balance=_balance(view),
    )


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

    draft = await create_draft(session, user, account_id, upload_file)

    skipped, skipped_cut = _cap(draft.skipped)
    failed, failed_cut = _cap(draft.failed)
    duplicates, duplicates_cut = _cap(draft.duplicates)

    return UploadResult(
        upload_id=getattr(request.state, "request_id", ""),
        account_id=draft.view.account.id,
        batch_id=draft.view.batch.id,
        batch_status=draft.view.batch.status,
        balance=_balance(draft.view),
        counters=draft.counters,
        has_internal_errors=draft.has_internal_errors,
        issues_truncated=skipped_cut or failed_cut or duplicates_cut,
        transactions=[
            TransactionResponse.model_validate(transaction)
            for transaction in draft.transactions
        ],
        duplicates=duplicates,
        skipped=skipped,
        failed=failed,
    )


@router.get("/{batch_id}")
async def get_batch(
    batch_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> BatchResponse:
    """Re-read a batch. The figures reflect any edit made since the upload."""
    structlog.contextvars.bind_contextvars(batch_id=str(batch_id))
    return _batch_response(await read_batch(session, user, batch_id))


@router.post("/{batch_id}/confirm")
async def confirm_batch(
    batch_id: UUID,
    data: ConfirmBatchRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ReconciliationResponse:
    """Commit the Draft and record the Reconciliation, as one action."""
    structlog.contextvars.bind_contextvars(batch_id=str(batch_id))
    reconciliation = await confirm_draft(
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
    removed = await discard_draft(session, user, batch_id)
    return DiscardBatchResponse(batch_id=batch_id, transactions_removed=removed)
