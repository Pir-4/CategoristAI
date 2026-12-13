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
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast
from uuid import UUID

import structlog
from fastapi import UploadFile
from sqlalchemy import CursorResult, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import BatchStatus, elapsed_ms
from app.core.exceptions import (
    AccountNotFoundError,
    BatchAlreadyConfirmedError,
    BatchNotFoundError,
    DraftAlreadyOpenError,
)
from app.models import (
    Account,
    Reconciliation,
    Transaction,
    UploadBatch,
    User,
)
from app.schemas.upload import UploadCounters, UploadIssue
from app.services.account_service import get_account_by_id, get_accounts
from app.services.balance_calculator import (
    BalanceFigures,
    Divergence,
    compute_balance,
    difference,
    find_first_divergence,
    last_reported_balance,
)
from app.services.balance_service import transactions_including_batch
from app.services.csv_service import read_upload
from app.services.institution_parser import CsvRow
from app.services.statement_reader import read_statement
from app.services.transaction_service import SaveReport, save_transactions

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class BatchView:
    """What a Draft is worth, and whether it agrees with the bank.

    These are the figures the owner compares against their banking app before
    confirming, so they are computed over the confirmed history *plus* this
    batch - a draft's rows mean nothing on their own.
    """

    batch: UploadBatch
    account: Account
    figures: BalanceFigures
    reported_booked: Decimal | None
    """The last Reported Balance the bank gave for this account, batch rows
    included. None when the file supplied none - the savings format."""

    booked_difference: Decimal | None
    """computed booked - reported_booked. None when there is no reference."""

    divergence: Divergence | None
    """The first row where the two running figures part company."""

    row_locations: dict[UUID, CsvRow] = field(default_factory=dict)
    """Where a freshly imported transaction sat in the uploaded file. Only
    populated by the upload itself; a later read has no file to point into,
    and falls back to the archived row in `raw_data`."""


@dataclass(frozen=True, slots=True)
class UploadDraft:
    """A BatchView plus what happened to every row of the file."""

    view: BatchView
    counters: UploadCounters
    transactions: list[Transaction]
    """The rows this upload actually wrote - the Draft's own contents, which
    the owner is meant to look at before confirming."""

    skipped: list[UploadIssue]
    failed: list[UploadIssue]
    duplicates: list[UploadIssue]
    has_internal_errors: bool


async def _require_account(
    session: AsyncSession, user: User, account_id: UUID
) -> Account:
    account = await get_account_by_id(
        session=session, user=user, account_id=account_id
    )
    if account is None:
        raise AccountNotFoundError(account_id=str(account_id))
    return account


async def _open_draft(
    session: AsyncSession, account_id: UUID
) -> UploadBatch | None:
    result = await session.execute(
        select(UploadBatch).where(
            UploadBatch.account_id == account_id,
            UploadBatch.status == BatchStatus.DRAFT,
        )
    )
    return result.scalar_one_or_none()


async def get_batch(
    session: AsyncSession, user: User, batch_id: UUID
) -> UploadBatch:
    """One batch, scoped to the accounts this user owns.

    The join is the authorisation check: somebody else's batch and a
    non-existent one are the same answer, so the id cannot be probed.
    """
    result = await session.execute(
        select(UploadBatch)
        .join(Account, UploadBatch.account_id == Account.id)
        .where(Account.user_id == user.id)
        .where(UploadBatch.id == batch_id)
    )
    batch = result.scalar_one_or_none()
    if batch is None:
        raise BatchNotFoundError(batch_id=str(batch_id))
    return batch


async def build_view(
    session: AsyncSession,
    user: User,
    batch: UploadBatch,
    account: Account,
    row_locations: dict[UUID, CsvRow] | None = None,
) -> BatchView:
    """Compute what this batch would make the account worth, and check it.

    Both answers come from the same ordered list, which is why an edit to a
    draft row shows up in the figures and in the divergence on the next read
    without anything being rebuilt.
    """
    transactions = await transactions_including_batch(
        session, user, account.id, batch.id
    )
    figures = compute_balance(transactions)
    reported_booked = last_reported_balance(transactions)
    return BatchView(
        batch=batch,
        account=account,
        figures=figures,
        reported_booked=reported_booked,
        booked_difference=difference(figures.booked, reported_booked),
        divergence=find_first_divergence(transactions),
        row_locations=row_locations or {},
    )


async def create_draft(
    session: AsyncSession,
    user: User,
    account_id: UUID,
    upload_file: UploadFile,
) -> UploadDraft:
    """Parse a statement into a new Draft on this account."""
    started = time.perf_counter()
    account = await _require_account(session, user, account_id)

    # Friendly refusal first - the database decides, but an IntegrityError
    # cannot say *which* draft is in the way, and that is what the owner
    # needs in order to go and deal with it.
    existing = await _open_draft(session, account_id)
    if existing is not None:
        error = DraftAlreadyOpenError(batch_id=str(existing.id))
        logger.warning(
            "upload.rejected",
            reason="draft_already_open",
            duration_ms=elapsed_ms(started),
            **error.log_fields(),
        )
        raise error

    user_accounts = await get_accounts(session, user)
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
        # between the check above and this insert.
        error = DraftAlreadyOpenError(account_id=str(account_id))
        logger.warning(
            "upload.rejected",
            reason="draft_already_open_race",
            duration_ms=elapsed_ms(started),
            **error.log_fields(),
        )
        raise error from ex

    # File order, not chain order: the Draft lists its rows and reports its
    # duplicates the way the owner's statement does. The chain order is for
    # the arithmetic, and the database applies it on every read.
    report: SaveReport = await save_transactions(
        session, user, statement.parsed, batch
    )

    # Where each saved row sat in the file, so a divergence can be reported
    # as "row 431 of your statement" rather than as a UUID.
    row_locations = {
        item.transaction.id: item.row
        for item in statement.parsed
        if item.transaction.id is not None
    }
    view = await build_view(session, user, batch, account, row_locations)

    counters = UploadCounters(
        total_rows=statement.total_rows,
        parsed=len(statement.parsed),
        saved=len(report.saved),
        duplicates=len(report.duplicates),
        skipped=len(statement.skipped),
        foreign_product=len(statement.foreign_product),
        failed=len(statement.failed),
    )
    # has_internal_errors implies failed: an internal error is a failed row.
    log_event = logger.warning if statement.failed else logger.info
    log_event(
        "upload.drafted",
        batch_id=str(batch.id),
        **counters.model_dump(),
        has_internal_errors=statement.has_internal_errors,
        booked=str(view.figures.booked),
        available=str(view.figures.available),
        reported_booked=(
            str(view.reported_booked)
            if view.reported_booked is not None
            else None
        ),
        booked_difference=(
            str(view.booked_difference)
            if view.booked_difference is not None
            else None
        ),
        diverged=view.divergence is not None,
        duration_ms=elapsed_ms(started),
    )
    return UploadDraft(
        view=view,
        counters=counters,
        transactions=report.saved,
        skipped=statement.skipped,
        failed=statement.failed,
        duplicates=report.duplicates,
        has_internal_errors=statement.has_internal_errors,
    )


async def read_batch(
    session: AsyncSession, user: User, batch_id: UUID
) -> BatchView:
    """Re-read a batch's figures - after editing one of its rows, say."""
    started = time.perf_counter()
    batch = await get_batch(session, user, batch_id)
    account = await _require_account(session, user, batch.account_id)
    view = await build_view(session, user, batch, account)
    logger.info(
        "batch.read",
        batch_id=str(batch_id),
        status=str(batch.status),
        booked=str(view.figures.booked),
        available=str(view.figures.available),
        diverged=view.divergence is not None,
        duration_ms=elapsed_ms(started),
    )
    return view


def _require_draft(batch: UploadBatch, action: str) -> None:
    """Confirming and discarding both need a batch that is still a draft.

    `action` is carried into the log line because this fires from two
    different flows and "which one" is the first thing you want to know.
    """
    if batch.status is not BatchStatus.DRAFT:
        error = BatchAlreadyConfirmedError(batch_id=str(batch.id))
        logger.warning(
            "batch.rejected",
            action=action,
            status=str(batch.status),
            **error.log_fields(),
        )
        raise error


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
    batch = await get_batch(session, user, batch_id)
    _require_draft(batch, action="confirm")
    account = await _require_account(session, user, batch.account_id)

    view = await build_view(session, user, batch, account)
    figures = view.figures
    reconciliation = Reconciliation(
        account_id=account.id,
        batch_id=batch.id,
        computed_booked=figures.booked,
        reported_booked=view.reported_booked,
        computed_available=figures.available,
        reported_available=reported_available,
        booked_difference=view.booked_difference,
        available_difference=figures.available - reported_available,
        # How far the history is actually checked against the bank. That is
        # the end of the *booked* chain, not of the figures: a pending card
        # payment moves the available figure but the bank has printed no
        # balance beside it, so nothing about it has been verified.
        #
        # Not the day it was confirmed either: a statement downloaded on
        # Sunday ends on Friday, and both dates are kept.
        reconciled_through=(
            datetime.combine(figures.booked_through, datetime.min.time())
            if figures.booked_through is not None
            else None
        ),
    )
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
    """Throw a Draft away, rows and all. Returns how many rows went.

    Only ever explicit: a draft may hold an hour of manual corrections, so
    nothing expires it on a timer.
    """
    started = time.perf_counter()
    logger.info("batch.discard.started", batch_id=str(batch_id))
    batch = await get_batch(session, user, batch_id)
    _require_draft(batch, action="discard")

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
