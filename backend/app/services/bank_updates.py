"""What a later statement says became of a pending payment.

A payment keeps its identity when the bank books or cancels it, so the later
statement brings it as a row the Account already holds. Such a row adds no
Transaction, but it is not a mere duplicate: it carries the payment's final
Bank State.

Nothing changes until the owner confirms (ADR-0002). A Draft keeps the news
as `BankUpdate` rows and is read with them applied to copies (`with_updates`);
confirming applies them to the Transactions themselves (`apply_updates`).
Both go through `_apply`, so what the owner was shown is what happens.
"""

from collections.abc import Iterable
from uuid import UUID

import structlog
from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import BankState
from app.models import BankUpdate, Transaction, UploadBatch

logger = structlog.get_logger(__name__)

_FROM_THE_FILE = (
    "batch_id",
    "statement_position",
    "bank_state",
    "completed_date",
    "reported_balance",
    "raw_data",
)
"""What the Transaction takes over from the later statement.

The Batch and the position go together, as a position only means something in
its own file. They move because banks book card payments many to a second:
the chain is then in the order of the file that booked them, and the place
the payment had while pending says nothing about it.

Not the owner's own work: a Category, a Note or a corrected amount stays."""


def is_news(stored: BankState, reported: BankState) -> bool:
    """Whether a statement moves a payment on. Pending is the only state that
    changes; settled and reverted are final, so an older file uploaded late
    never takes a payment back to pending."""
    return stored is BankState.PENDING and reported is not BankState.PENDING


def bank_update(
    batch: UploadBatch, transaction_id: UUID, reported: Transaction
) -> BankUpdate:
    """The news `reported`, a row of this Batch's file, brings about a stored
    Transaction."""
    return BankUpdate(
        transaction_id=transaction_id,
        batch_id=batch.id,
        statement_position=reported.statement_position,
        bank_state=reported.bank_state,
        completed_date=reported.completed_date,
        reported_balance=reported.reported_balance,
        raw_data=reported.raw_data,
    )


def _apply(update: BankUpdate, transaction: Transaction) -> None:
    for name in _FROM_THE_FILE:
        setattr(transaction, name, getattr(update, name))


def _copy(transaction: Transaction) -> Transaction:
    """The same row outside the session, so that nothing done to it is ever
    written."""
    columns = inspect(Transaction).column_attrs.keys()
    return Transaction(**{name: getattr(transaction, name) for name in columns})


async def updates_of(
    session: AsyncSession, batch_id: UUID
) -> dict[UUID, BankUpdate]:
    """What this Batch's file says of payments stored before it, by
    Transaction id. Only ever called with a Batch resolved through
    `ownership`, or one being created."""
    result = await session.execute(
        select(BankUpdate).where(BankUpdate.batch_id == batch_id)
    )
    return {update.transaction_id: update for update in result.scalars()}


async def with_updates(
    session: AsyncSession,
    batch_id: UUID,
    transactions: Iterable[Transaction],
) -> list[Transaction]:
    """The Transactions as this Batch leaves them. An updated one is a copy:
    the stored row stays as it is. For a confirmed Batch nothing differs."""
    updates = await updates_of(session, batch_id)
    seen = []
    for transaction in transactions:
        update = updates.get(transaction.id)
        if update is not None:
            transaction = _copy(transaction)
            _apply(update, transaction)
        seen.append(transaction)
    return seen


async def apply_updates(session: AsyncSession, batch: UploadBatch) -> int:
    """Make a Draft's news the Transactions' own, and say how many there
    were. Not committed: that is the confirmation's to do."""
    result = await session.execute(
        select(BankUpdate, Transaction)
        .join(Transaction, BankUpdate.transaction_id == Transaction.id)
        .where(BankUpdate.batch_id == batch.id)
    )
    pairs = result.tuples().all()
    for update, transaction in pairs:
        _apply(update, transaction)
    logger.debug(
        "bank_updates.applied", batch_id=str(batch.id), count=len(pairs)
    )
    return len(pairs)
