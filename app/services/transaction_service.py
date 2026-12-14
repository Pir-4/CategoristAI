import time
from dataclasses import dataclass, field
from uuid import UUID

import structlog
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ErrorCode, elapsed_ms
from app.core.exceptions import (
    AppError,
    CategoryNotFoundError,
    DuplicateTransactionError,
    TransactionCategoryNotFoundError,
    TransactionPersistError,
)
from app.models import Transaction, UploadBatch, User
from app.schemas import TransactionUpdate
from app.schemas.upload import UploadIssue
from app.services.institution_parser import ParsedTransaction
from app.services.ownership import (
    owned_category,
    owned_transaction,
    owned_transactions,
)
from app.services.transaction_identity import split_duplicates

logger = structlog.get_logger(__name__)

# PostgreSQL SQLSTATEs. An edit can break two different constraints and the
# client deserves to know which: an unknown category is not a duplicate.
_UNIQUE_VIOLATION = "23505"
_FOREIGN_KEY_VIOLATION = "23503"


def _sqlstate(ex: IntegrityError) -> str | None:
    """Pull the SQLSTATE out of whichever driver exception is underneath."""
    orig = ex.orig
    for candidate in (orig, getattr(orig, "__cause__", None)):
        state = getattr(candidate, "sqlstate", None) or getattr(
            candidate, "pgcode", None
        )
        if state:
            return str(state)
    return None


@dataclass(slots=True)
class SaveReport:
    saved: list[Transaction] = field(default_factory=list)
    duplicates: list[UploadIssue] = field(default_factory=list)


async def get_transactions(
    session: AsyncSession,
    user: User,
) -> list[Transaction]:
    result = await session.execute(owned_transactions(user))
    transactions = list(result.scalars().all())
    logger.debug("transactions.listed", count=len(transactions))
    return transactions


async def update_transaction(
    session: AsyncSession,
    user: User,
    transaction_id: UUID,
    data: TransactionUpdate,
) -> Transaction:
    """Apply a partial update. Raises TransactionNotFoundError if the
    transaction is not one of this user's."""
    started = time.perf_counter()
    payload = data.model_dump(exclude_none=True)
    changed_fields = sorted(payload)
    log = logger.bind(transaction_id=str(transaction_id))
    log.info("transaction.update.started", fields=changed_fields)

    transaction = await owned_transaction(session, user, transaction_id)

    if not payload:
        # Every field was None, so there is nothing to apply. Skip the commit
        # and the refresh - a round trip and a SELECT that change nothing -
        # and, more importantly, do not log this as an update that happened.
        # The fetch above still ran: the response body needs the row, and an
        # unknown id must still be a 404 no matter how empty the body is.
        log.info(
            "transaction.update.skipped",
            reason="empty_payload",
            duration_ms=elapsed_ms(started),
        )
        return transaction

    category_id = payload.get("category_id")
    if category_id is not None:
        try:
            await owned_category(session, user, category_id)
        except CategoryNotFoundError as ex:
            # Not a 404: the path named a transaction that exists. What is
            # wrong is a reference in the body, and the client is told so.
            raise TransactionCategoryNotFoundError(
                category_id=str(category_id)
            ) from ex

    for key, value in payload.items():
        setattr(transaction, key, value)

    try:
        await session.commit()
    except IntegrityError as ex:
        await session.rollback()
        state = _sqlstate(ex)
        conflict: AppError
        if state == _FOREIGN_KEY_VIOLATION:
            # The only FK the payload can move is category_id, and it was
            # checked above - so reaching here means the category was deleted
            # between that check and this commit. Same answer for the caller.
            conflict = TransactionCategoryNotFoundError(
                category_id=str(payload.get("category_id"))
            )
        elif state == _UNIQUE_VIOLATION:
            # Editing the merchant can collide with the transaction identity
            # constraint (TRANSACTION_IDENTITY).
            conflict = DuplicateTransactionError(fields=changed_fields)
        else:
            # An unknown constraint: we cannot say what the user did
            # wrong, so this is ours - it becomes a 500. No exc_info here:
            # the traceback is logged once, by http.unhandled_exception at
            # the outer edge. This line carries what that one cannot see -
            # the transaction, the fields, the SQLSTATE - and the two are
            # joined by request_id.
            log.error(
                "transaction.update.failed",
                fields=changed_fields,
                sqlstate=state,
            )
            raise
        raise conflict from ex

    await session.refresh(transaction)
    log.info(
        "transaction.updated",
        account_id=str(transaction.account_id),
        fields=changed_fields,
        duration_ms=elapsed_ms(started),
    )
    return transaction


async def save_transactions(
    session: AsyncSession,
    user: User,
    parsed: list[ParsedTransaction],
    batch: UploadBatch,
) -> SaveReport:
    """Add the parsed rows to a batch, skipping ones already stored.

    Flushed, not committed: the batch and its rows are one unit, and the
    Draft lifecycle that owns the batch decides when that unit is committed.
    """
    started = time.perf_counter()
    logger.debug(
        "transactions.save.started",
        candidates=len(parsed),
        batch_id=str(batch.id),
    )

    split = await split_duplicates(session, parsed)
    report = SaveReport(
        saved=[item.transaction for item in split.new],
        duplicates=[
            UploadIssue(
                row_number=item.row.number,
                line_number=item.row.line,
                code=ErrorCode.DUPLICATE_TRANSACTION,
                message="Transaction already imported",
            )
            for item in split.duplicates
        ],
    )
    for transaction in report.saved:
        transaction.batch_id = batch.id

    session.add_all(report.saved)
    try:
        await session.flush()
    except SQLAlchemyError as ex:
        await session.rollback()
        logger.exception(
            "transactions.persist_failed", batch_size=len(report.saved)
        )
        raise TransactionPersistError(batch_size=len(report.saved)) from ex

    logger.info(
        "transactions.saved",
        saved=len(report.saved),
        duplicates=len(report.duplicates),
        batch_id=str(batch.id),
        user_id=str(user.id),
        duration_ms=elapsed_ms(started),
    )
    return report
