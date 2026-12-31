import time
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import (
    CATEGORISABLE_TYPES,
    ErrorCode,
    elapsed_ms,
)
from app.core.exceptions import (
    AppError,
    DuplicateTransactionError,
    SpreadWithoutCategoryError,
    TransactionCategoryNotFoundError,
    TransactionInReimbursementError,
    TransactionPersistError,
    TransactionTypeNotCategorisableError,
)
from app.models import Spread, Transaction, UploadBatch, User
from app.schemas import TransactionUpdate
from app.schemas.upload import UploadIssue
from app.services import reimbursement_service
from app.services.balance_calculator import newest_purchase_first
from app.services.bank_updates import bank_updates
from app.services.category_service import usable_category
from app.services.filing_service import left_to_file
from app.services.institution_parser import ParsedTransaction
from app.services.missing_payments import ask_about_missing
from app.services.ownership import (
    owned_account,
    owned_category,
    owned_transaction,
    owned_transactions,
)
from app.services.settlement import status_of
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
    updated: int = 0
    """How many payments stored as pending the statement moves on."""

    duplicates: list[UploadIssue] = field(default_factory=list)


async def get_transactions(
    session: AsyncSession,
    user: User,
    *,
    uncategorised: bool = False,
    account_id: UUID | None = None,
    category_id: UUID | None = None,
) -> list[Transaction]:
    """This user's Transactions, narrowed when asked, in the order of an
    Account's history (`newest_purchase_first`). An `account_id` or
    `category_id` that is not the user's raises its typed not-found, as a
    missing one does, rather than answering with an empty list that would
    tell the two apart.

    `uncategorised` keeps what still needs filing, by the one rule the counts
    share (`filing_service.left_to_file`).
    """
    query = (
        await left_to_file(session, user)
        if uncategorised
        else owned_transactions(user)
    )
    if account_id is not None:
        await owned_account(session, user, account_id)
        query = query.where(Transaction.account_id == account_id)
    if category_id is not None:
        await owned_category(session, user, category_id)
        query = query.where(Transaction.category_id == category_id)
    result = await session.execute(query)
    transactions = newest_purchase_first(result.scalars())
    logger.debug(
        "transactions.listed",
        count=len(transactions),
        uncategorised=uncategorised,
    )
    return transactions


async def _check_assignable(
    session: AsyncSession,
    user: User,
    transaction: Transaction,
    category_id: UUID,
) -> None:
    """Refuse filing `transaction` under a Category it may not carry.

    Called only for a new assignment: the Category the Transaction already
    holds is sent back unchanged by any client that resends the whole row,
    and archiving must not turn that innocent edit into a refusal.

    The order is part of the contract. The facts about the caller's own row
    come first and leak nothing: its type, then whether its purchases
    already carry the Categories (a transfer in a Reimbursement). The
    Category itself is checked last, by the rule purchases share.
    """
    if transaction.transaction_type not in CATEGORISABLE_TYPES:
        raise TransactionTypeNotCategorisableError(
            transaction_type=str(transaction.transaction_type)
        )
    if transaction.reimbursement_id is not None:
        raise TransactionInReimbursementError(
            reimbursement_id=str(transaction.reimbursement_id)
        )
    await usable_category(session, user, category_id)


def _spread_after(
    transaction: Transaction, changes: dict[str, Any]
) -> Spread | None:
    """The months the Transaction covers once `changes` are applied: those it
    has, unless others were sent, and none without a Category."""
    if changes.get("category_id", transaction.category_id) is None:
        if changes.get("spread") is not None:
            raise SpreadWithoutCategoryError(transaction_id=str(transaction.id))
        return None
    if "spread" not in changes:
        return transaction.spread
    sent = changes["spread"]
    if sent is None:
        return None
    paid_in = transaction.start_date.date().replace(day=1)
    return Spread(sent["months"], sent.get("first_month") or paid_in)


async def update_transaction(
    session: AsyncSession,
    user: User,
    transaction_id: UUID,
    data: TransactionUpdate,
) -> Transaction:
    """Apply a partial update. Raises TransactionNotFoundError if the
    transaction is not one of this user's.

    Sending `category_id` files the Transaction (or clears it, as null) and
    moves its Status with it: the Status is never written by the client.
    The months it covers (GLOSSARY: Spread Payment) go with the Category.
    A transfer in a Reimbursement takes its Status from the group, and an
    edit to it runs the settlement check first (ADR-0005).
    """
    started = time.perf_counter()
    changes = data.changes()
    changed_fields = sorted(changes)
    log = logger.bind(transaction_id=str(transaction_id))
    log.info("transaction.update.started", fields=changed_fields)

    # Locked: whether it may be filed depends on its type, which a change of
    # Aliases moves.
    transaction = await owned_transaction(
        session, user, transaction_id, for_update=True
    )

    if not changes:
        # Nothing was sent, or only nulls on fields that cannot hold one,
        # so there is nothing to apply. Skip the commit and the refresh - a
        # round trip and a SELECT that change nothing - and, more
        # importantly, do not log this as an update that happened.
        # The fetch above still ran: the response body needs the row, and an
        # unknown id must still be a 404 no matter how empty the body is.
        log.info(
            "transaction.update.skipped",
            reason="empty_payload",
            duration_ms=elapsed_ms(started),
        )
        return transaction

    category_id = changes.get("category_id")
    if category_id is not None and category_id != transaction.category_id:
        await _check_assignable(session, user, transaction, category_id)

    spread = _spread_after(transaction, changes)

    if transaction.reimbursement_id is not None:
        # Before anything is written: refused if the new amount is not
        # outgoing, or would leave the purchases above the transfers;
        # otherwise every transfer of the group, this one included, gets
        # its Status from the group as the edit leaves it. Run for any
        # edit, not only an amount, so a `category_id: null` cannot knock a
        # settled transfer's Status off.
        await reimbursement_service.check_transfer_edit(
            session,
            user,
            transaction.reimbursement_id,
            transaction,
            changes.get("amount", transaction.amount),
        )

    for key, value in {**changes, "spread": spread}.items():
        setattr(transaction, key, value)
    if "category_id" in changes and transaction.reimbursement_id is None:
        # Derived from what was sent, not only from what changed, so a row
        # whose Status was once set by hand comes back in step the next
        # time its Category is touched.
        transaction.status = status_of(
            has_category=category_id is not None, settled=False
        )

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
                category_id=str(category_id)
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
        status=str(transaction.status),
        duration_ms=elapsed_ms(started),
    )
    return transaction


async def save_transactions(
    session: AsyncSession,
    user: User,
    parsed: list[ParsedTransaction],
    batch: UploadBatch,
) -> SaveReport:
    """Add the parsed rows to a batch, skipping ones already stored. What
    they say of a payment stored as pending is kept beside the batch, and so
    is the question about one they should have and do not.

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
        updated=len(split.updates),
        duplicates=[
            UploadIssue(
                row_number=item.row.number,
                line_number=item.row.line,
                code=ErrorCode.DUPLICATE_TRANSACTION,
                message="Transaction already imported",
                transaction_id=transaction_id,
            )
            for transaction_id, item in split.duplicates.items()
        ],
    )
    updates = await bank_updates(
        session,
        batch,
        {
            transaction_id: item.transaction
            for transaction_id, item in split.updates.items()
        },
    )
    for transaction in report.saved:
        transaction.batch_id = batch.id

    session.add_all(report.saved)
    session.add_all(updates)
    try:
        await session.flush()
    except SQLAlchemyError as ex:
        await session.rollback()
        logger.exception(
            "transactions.persist_failed", batch_size=len(report.saved)
        )
        raise TransactionPersistError(batch_size=len(report.saved)) from ex

    missing = await ask_about_missing(
        session,
        batch,
        [item.transaction for item in parsed],
        found={*split.updates, *split.duplicates},
    )
    logger.info(
        "transactions.saved",
        saved=len(report.saved),
        updated=report.updated,
        duplicates=len(report.duplicates),
        missing=missing,
        batch_id=str(batch.id),
        user_id=str(user.id),
        duration_ms=elapsed_ms(started),
    )
    return report
