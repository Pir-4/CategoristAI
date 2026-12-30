"""The upload lifecycle: a statement becomes a Draft, then history.

The orchestration lives here rather than in the route handler so that the
draft lifecycle sits on a seam that can be tested. The endpoint's remaining
job is HTTP: bind the account id, hand back the schema.

An upload does not enter the account's history. It creates an Upload Batch
held as a Draft - visible, editable, counted in the figure shown for review,
but not in what the account is confirmed to be worth. Confirming it and
reconciling it are one action, so there is no state in which rows are history
and nothing checked them.
"""

import time
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, cast
from uuid import UUID

import structlog
from fastapi import UploadFile
from sqlalchemy import CursorResult, delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import (
    BatchStatus,
    MissingPaymentAnswer,
    elapsed_ms,
    settings,
)
from app.core.exceptions import (
    AccountClosedError,
    BatchAlreadyConfirmedError,
    DraftAlreadyOpenError,
)
from app.models import (
    Account,
    BankUpdate,
    Reconciliation,
    Transaction,
    UploadBatch,
    User,
)
from app.schemas.upload import UploadCounters, UploadIssue, UploadReport
from app.services.balance_calculator import ChainReading, read_chain
from app.services.balance_service import transactions_including_batch
from app.services.bank_updates import (
    apply_updates,
    updates_of,
    with_updates,
)
from app.services.csv_service import read_upload
from app.services.missing_payments import (
    MissingPaymentView,
    answer_missing,
    apply_answers,
    drop_questions,
    missing_payments,
)
from app.services.ownership import (
    owned_account,
    owned_accounts,
    owned_batch,
    owned_transactions,
)
from app.services.statement_reader import Statement, read_statement
from app.services.transaction_service import SaveReport, save_transactions

logger = structlog.get_logger(__name__)


def stored_report(batch: UploadBatch) -> UploadReport | None:
    """What the upload reported, read back from the batch. None for a batch
    from before reports were kept."""
    stored = batch.report
    return None if stored is None else UploadReport.model_validate(stored)


@dataclass(frozen=True, slots=True)
class BatchView:
    """What a Draft is worth, and whether it agrees with the bank.

    These are the figures the owner compares against their banking app before
    confirming, so they are computed over the confirmed history *plus* this
    batch - a draft's rows mean nothing on their own.
    """

    batch: UploadBatch
    account: Account
    reading: ChainReading
    """The account's Balance Chain with this batch's rows in it."""

    @property
    def period(self) -> tuple[date, date] | None:
        """The first and last day of the rows the batch adds or updates - the
        day each was completed, which is the one a Balance counts it on. None
        when there are none."""
        days = [
            transaction.completed_date.date()
            for transaction in self.reading.chain
            if transaction.batch_id == self.batch.id
        ]
        return (min(days), max(days)) if days else None

    @property
    def report(self) -> UploadReport | None:
        """What the upload reported."""
        return stored_report(self.batch)


@dataclass(frozen=True, slots=True)
class UploadDraft:
    """A BatchView plus what happened to every row of the file."""

    view: BatchView
    report: UploadReport
    transactions: list[Transaction]
    """The rows this upload actually wrote - the Draft's own contents, which
    the owner is meant to look at before confirming."""


@dataclass(frozen=True, slots=True)
class BatchRow:
    """One row of a batch, as the batch leaves it."""

    transaction: Transaction
    row_number: int | None
    """Where the batch's own file has it."""

    was_pending: bool = False
    """The account held it before: the batch says what became of it."""

    pending_merchant: str | None = None
    """The name it was pending under, when the bank has changed it."""


def _cap(issues: list[UploadIssue]) -> list[UploadIssue]:
    """Bound the report: a fully broken file would otherwise be stored whole
    beside its batch, and sent back on every read."""
    return issues[: settings.upload.max_issues_in_response]


def _build_report(statement: Statement, saved: SaveReport) -> UploadReport:
    """What became of every row: exact counters, and capped lists."""
    lists = {
        "duplicates": saved.duplicates,
        "skipped": statement.skipped,
        "failed": statement.failed,
    }
    capped = {name: _cap(issues) for name, issues in lists.items()}
    return UploadReport(
        counters=UploadCounters(
            total_rows=statement.total_rows,
            parsed=len(statement.parsed),
            saved=len(saved.saved),
            updated=saved.updated,
            duplicates=len(saved.duplicates),
            skipped=len(statement.skipped),
            foreign_product=len(statement.foreign_product),
            failed=len(statement.failed),
        ),
        has_internal_errors=statement.has_internal_errors,
        issues_truncated=any(
            len(capped[name]) < len(issues) for name, issues in lists.items()
        ),
        **capped,
    )


async def open_drafts(
    session: AsyncSession, account_ids: list[UUID]
) -> dict[UUID, UUID]:
    """The unconfirmed batch of each account that has one, by account id.
    Only ever called with accounts resolved through `ownership`."""
    result = await session.execute(
        select(UploadBatch.account_id, UploadBatch.id).where(
            UploadBatch.account_id.in_(account_ids),
            UploadBatch.status == BatchStatus.DRAFT,
        )
    )
    drafts = dict(result.tuples().all())
    logger.debug("drafts.listed", accounts=len(account_ids), count=len(drafts))
    return drafts


async def build_view(
    session: AsyncSession,
    user: User,
    batch: UploadBatch,
    account: Account,
) -> BatchView:
    """Read the Balance Chain this batch would give the account."""
    transactions = await transactions_including_batch(
        session, user, account.id, batch.id
    )
    return BatchView(
        batch=batch, account=account, reading=read_chain(transactions)
    )


async def create_draft(
    session: AsyncSession,
    user: User,
    account_id: UUID,
    upload_file: UploadFile,
) -> UploadDraft:
    """Parse a statement into a new Draft on this account.

    The account stays locked until the Draft is committed: it cannot be
    closed or deleted under an upload that has already checked it is open.
    """
    started = time.perf_counter()
    account = await owned_account(session, user, account_id, for_update=True)
    if not account.is_active:
        raise AccountClosedError(account_id=str(account_id))

    # Friendly refusal first - the database decides, but an IntegrityError
    # cannot say *which* draft is in the way, and that is what the owner
    # needs in order to go and deal with it.
    drafts = await open_drafts(session, [account_id])
    if account_id in drafts:
        raise DraftAlreadyOpenError(batch_id=str(drafts[account_id]))

    user_accounts = await owned_accounts(session, user)
    statement = read_statement(
        await read_upload(upload_file),
        account,
        user_accounts,
        filename=upload_file.filename,
    )

    batch = UploadBatch(
        account_id=account.id,
        status=BatchStatus.DRAFT,
        filename=upload_file.filename,
    )
    session.add(batch)
    try:
        await session.flush()
    except IntegrityError as ex:
        await session.rollback()
        # The only constraint on upload_batches is the partial unique index
        # that allows one draft per account: a concurrent upload won the race
        # between the check above and this insert. Which draft that is cannot
        # be known from here, so the error names the account instead.
        raise DraftAlreadyOpenError(account_id=str(account_id)) from ex

    # File order, not chain order: the report lists its duplicates the way
    # the owner's statement does.
    saved: SaveReport = await save_transactions(
        session, user, statement.parsed, batch
    )
    report = _build_report(statement, saved)
    batch.report = report.model_dump(mode="json")

    view = await build_view(session, user, batch, account)
    reading = view.reading
    # One commit, last: the batch, its rows and the figures the owner is
    # shown exist together or not at all. Committing earlier would leave a
    # Draft behind whenever reading it failed - and an open Draft blocks the
    # next upload to the account until somebody discards it by hand.
    await session.commit()

    # has_internal_errors implies failed: an internal error is a failed row.
    log_event = logger.warning if statement.failed else logger.info
    log_event(
        "upload.drafted",
        batch_id=str(batch.id),
        **report.counters.model_dump(),
        has_internal_errors=statement.has_internal_errors,
        booked=str(reading.figures.booked),
        available=str(reading.figures.available),
        reported_booked=(
            str(reading.reported_booked)
            if reading.reported_booked is not None
            else None
        ),
        booked_difference=(
            str(reading.booked_difference)
            if reading.booked_difference is not None
            else None
        ),
        diverged=reading.divergence is not None,
        duration_ms=elapsed_ms(started),
    )
    return UploadDraft(view=view, report=report, transactions=saved.saved)


async def read_batch(
    session: AsyncSession, user: User, batch_id: UUID
) -> BatchView:
    """Re-read a batch's figures - after editing one of its rows, say."""
    started = time.perf_counter()
    batch = await owned_batch(session, user, batch_id)
    account = await owned_account(session, user, batch.account_id)
    view = await build_view(session, user, batch, account)
    logger.info(
        "batch.read",
        batch_id=str(batch_id),
        status=str(batch.status),
        booked=str(view.reading.figures.booked),
        available=str(view.reading.figures.available),
        diverged=view.reading.divergence is not None,
        duration_ms=elapsed_ms(started),
    )
    return view


def _name_before(update: BankUpdate | None) -> str | None:
    """The name a payment had while pending, when it has another now."""
    if update is None or update.pending_merchant == update.merchant:
        return None
    return update.pending_merchant


async def read_batch_transactions(
    session: AsyncSession, user: User, batch_id: UUID
) -> list[BatchRow]:
    """The rows a batch adds or updates, the newest first, as a banking app
    lists them. Each still knows its position in the file.
    """
    batch = await owned_batch(session, user, batch_id)
    updates = await updates_of(session, batch.id)
    result = await session.execute(
        owned_transactions(user).where(
            or_(
                Transaction.batch_id == batch.id,
                Transaction.id.in_(updates.keys()),
            )
        )
    )
    # The Balance Chain backwards: `read_chain` owns that order, ties within
    # one second included, and reads an updated row where this file puts it.
    chain = read_chain(
        await with_updates(session, batch.id, result.scalars())
    ).chain
    transactions = chain[::-1]
    logger.debug(
        "transactions.listed",
        batch_id=str(batch_id),
        count=len(transactions),
    )
    return [
        BatchRow(
            transaction=each,
            row_number=each.statement_position,
            was_pending=each.id in updates,
            pending_merchant=_name_before(updates.get(each.id)),
        )
        for each in transactions
    ]


async def read_known_transactions(
    session: AsyncSession, user: User, batch_id: UUID
) -> list[BatchRow]:
    """The Transactions the account already held when the batch's file brought
    them again, the newest first. They are not the batch's own, and are read
    as they are now. As many as the report lists; none for a batch whose
    report did not keep which they were.
    """
    batch = await owned_batch(session, user, batch_id)
    report = stored_report(batch)
    row_numbers = {
        issue.transaction_id: issue.row_number
        for issue in (report.duplicates if report else [])
        if issue.transaction_id is not None
    }
    result = await session.execute(
        owned_transactions(user).where(Transaction.id.in_(row_numbers))
    )
    transactions = read_chain(result.scalars().all()).chain[::-1]
    logger.debug(
        "transactions.known_listed",
        batch_id=str(batch_id),
        count=len(transactions),
    )
    return [
        BatchRow(transaction=each, row_number=row_numbers[each.id])
        for each in transactions
    ]


def _require_draft(batch: UploadBatch) -> None:
    """Confirming and discarding both need a batch that is still a draft."""
    if batch.status is not BatchStatus.DRAFT:
        raise BatchAlreadyConfirmedError(batch_id=str(batch.id))


async def read_missing_payments(
    session: AsyncSession, user: User, batch_id: UUID
) -> list[MissingPaymentView]:
    """The pending payments a Draft's file covers and does not have, the
    newest first. None once it is confirmed."""
    batch = await owned_batch(session, user, batch_id)
    views = await missing_payments(session, user, batch)
    logger.debug(
        "missing_payments.listed", batch_id=str(batch_id), count=len(views)
    )
    return views


async def answer_missing_payment(
    session: AsyncSession,
    user: User,
    batch_id: UUID,
    transaction_id: UUID,
    answer: MissingPaymentAnswer,
    same_as_id: UUID | None,
) -> None:
    """Say what became of a payment the Draft asks about. Its figures count
    the answer at once, the Account's own when it is confirmed."""
    started = time.perf_counter()
    batch = await owned_batch(session, user, batch_id, for_update=True)
    _require_draft(batch)
    await answer_missing(
        session, user, batch, transaction_id, answer, same_as_id
    )
    await session.commit()
    logger.info(
        "missing_payment.answered",
        batch_id=str(batch_id),
        transaction_id=str(transaction_id),
        answer=str(answer),
        duration_ms=elapsed_ms(started),
    )


async def confirm_draft(
    session: AsyncSession,
    user: User,
    batch_id: UUID,
    reported_available: Decimal,
) -> Reconciliation:
    """Commit a Draft to history and record the Reconciliation, as one act.

    `reported_available` is the figure the owner read in their banking app -
    the reference the statement cannot provide, because the statement does
    not know about a card payment the bank has not booked yet.

    A confirmation whose figures disagree succeeds, and the difference is
    stored rather than thrown away. Blocking it would strand an account
    forever on a discrepancy the owner cannot explain, with disabling the
    check as the only way out.
    """
    started = time.perf_counter()
    logger.info(
        "batch.confirm.started",
        batch_id=str(batch_id),
        reported_available=str(reported_available),
    )
    batch = await owned_batch(session, user, batch_id, for_update=True)
    _require_draft(batch)
    account = await owned_account(session, user, batch.account_id)

    view = await build_view(session, user, batch, account)
    reconciliation = Reconciliation(
        account_id=account.id,
        batch_id=batch.id,
        **asdict(view.reading.reconcile(reported_available)),
    )
    updated = await apply_updates(session, batch)
    resolved = await apply_answers(session, batch)
    batch.status = BatchStatus.CONFIRMED
    batch.confirmed_at = datetime.now(UTC)
    session.add(reconciliation)
    # One commit: the rows become history and the reconciliation exists, or
    # neither happens. There is no window in which rows are confirmed and
    # nothing checked them.
    await session.commit()
    await session.refresh(reconciliation)

    logger.info(
        "batch.confirmed",
        batch_id=str(batch.id),
        account_id=str(account.id),
        reconciliation_id=str(reconciliation.id),
        updated=updated,
        resolved=resolved,
        computed_booked=str(reconciliation.computed_booked),
        reported_booked=(
            str(reconciliation.reported_booked)
            if reconciliation.reported_booked is not None
            else None
        ),
        computed_available=str(reconciliation.computed_available),
        reported_available=str(reconciliation.reported_available),
        booked_difference=(
            str(reconciliation.booked_difference)
            if reconciliation.booked_difference is not None
            else None
        ),
        available_difference=str(reconciliation.available_difference),
        duration_ms=elapsed_ms(started),
    )
    return reconciliation


async def discard_draft(
    session: AsyncSession, user: User, batch_id: UUID
) -> int:
    """Throw a Draft away, rows and all. Returns how many rows went. A
    payment it would have updated or asked about stays pending, as it was.

    Only ever explicit: a draft may hold an hour of manual corrections, so
    nothing expires it on a timer.
    """
    started = time.perf_counter()
    logger.info("batch.discard.started", batch_id=str(batch_id))
    batch = await owned_batch(session, user, batch_id, for_update=True)
    _require_draft(batch)

    await session.execute(
        delete(BankUpdate).where(BankUpdate.batch_id == batch.id)
    )
    await drop_questions(session, batch)
    # DML returns a CursorResult at runtime; AsyncSession.execute is typed
    # as the generic Result, which has no rowcount.
    result = cast(
        CursorResult[Any],
        await session.execute(
            delete(Transaction).where(Transaction.batch_id == batch.id)
        ),
    )
    removed = result.rowcount or 0
    await session.delete(batch)
    await session.commit()

    logger.info(
        "batch.discarded",
        batch_id=str(batch_id),
        account_id=str(batch.account_id),
        transactions_removed=removed,
        duration_ms=elapsed_ms(started),
    )
    return removed
