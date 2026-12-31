"""What a later statement says became of a pending payment.

The later statement brings the payment as a row the Account already holds,
though maybe under another name (`transaction_identity`). Such a row adds no
Transaction, but it is not a mere duplicate: it carries the payment's final
Bank State.

Nothing changes until the owner confirms (ADR-0002). A Draft keeps the news
as `BankUpdate` rows and is read with them applied to copies (`with_updates`);
confirming applies them to the Transactions themselves (`apply_updates`).
Both go through `_apply`, so what the owner was shown is what happens.
"""

from collections.abc import Iterable, Mapping
from uuid import UUID

import structlog
from sqlalchemy import inspect, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import BankState
from app.models import BankUpdate, Transaction, UploadBatch

logger = structlog.get_logger(__name__)

_FROM_THE_FILE = (
    "merchant",
    "occurrence",
    "batch_id",
    "statement_position",
    "bank_state",
    "completed_date",
    "reported_balance",
    "raw_data",
)
"""What the Transaction takes over from the later statement.

The name and its occurrence are what the next statement will know the payment
by. The Batch and the position go together, as a position only means something
in its own file. They move because banks book card payments many to a second:
the chain is then in the order of the file that booked them, and the place
the payment had while pending says nothing about it.

Not the owner's own work: a Category, the months it covers or a Note
stays."""


def is_news(stored: BankState, reported: BankState) -> bool:
    """Whether a statement moves a payment on. Never back to pending, as an
    older file uploaded late would. Settled is final. Reverted is not: the
    owner may have said it of a payment the bank then books
    (`missing_payments`), and booked money did move."""
    if stored is BankState.PENDING:
        return reported is not BankState.PENDING
    return stored is BankState.REVERTED and reported is BankState.SETTLED


async def bank_updates(
    session: AsyncSession,
    batch: UploadBatch,
    reported: Mapping[UUID, Transaction],
) -> list[BankUpdate]:
    """The news this Batch's file brings about stored Transactions, from its
    rows by the id of the Transaction each is about."""
    result = await session.execute(
        select(Transaction.id, Transaction.merchant).where(
            Transaction.id.in_(reported)
        )
    )
    return [
        BankUpdate(
            transaction_id=transaction_id,
            batch_id=batch.id,
            pending_merchant=pending_merchant,
            merchant=reported[transaction_id].merchant,
            occurrence=reported[transaction_id].occurrence,
            statement_position=reported[transaction_id].statement_position,
            bank_state=reported[transaction_id].bank_state,
            completed_date=reported[transaction_id].completed_date,
            reported_balance=reported[transaction_id].reported_balance,
            raw_data=reported[transaction_id].raw_data,
        )
        for transaction_id, pending_merchant in result.tuples()
    ]


def _apply(update: BankUpdate, transaction: Transaction) -> None:
    for name in _FROM_THE_FILE:
        setattr(transaction, name, getattr(update, name))


def detached_copy(transaction: Transaction) -> Transaction:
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
            transaction = detached_copy(transaction)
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
