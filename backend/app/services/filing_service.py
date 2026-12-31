"""Which money counts, and what of it is left to file.

`money_that_counts` is the one rule of what Statistics are made of, and
`left_to_file` is the part of it the user is still to give a Category: the list
of an Account and the number beside it. Statistics build their "not filed" on
the same `without_category`, so they differ in Reimbursements alone: the list
has the transfers of one that is not settled, Statistics what these have not
accounted for yet. A new condition goes into the first of these functions it is
true of, and nowhere else.
"""

import time
from collections.abc import Collection
from uuid import UUID

import structlog
from sqlalchemy import Select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import (
    CATEGORISABLE_TYPES,
    BankState,
    TransactionType,
    elapsed_ms,
)
from app.models import Account, Transaction, UploadBatch, User
from app.services import reimbursement_service
from app.services.balance_service import IS_CONFIRMED
from app.services.ownership import owned_accounts, owned_transactions

logger = structlog.get_logger(__name__)


def money_that_counts(
    user: User, types: Collection[TransactionType] = CATEGORISABLE_TYPES
) -> Select[tuple[Transaction]]:
    """A query over this user's Transactions of these types that count,
    unexecuted, for the caller to narrow. `Account` is joined.

    The confirmed history: a Draft's rows may yet be thrown away with it. Not
    REVERTED, which never moved money (GLOSSARY: Bank State); a pending
    payment counts, as the money is spent. Not made before its Account's
    Filing Start: by the Purchase Day, since the bank may book it days later.
    """
    return _whenever_made(user, types).where(
        # The day itself is in: compared with a moment, it is its midnight.
        or_(
            Account.filing_start.is_(None),
            Transaction.start_date >= Account.filing_start,
        )
    )


def _whenever_made(
    user: User, types: Collection[TransactionType]
) -> Select[tuple[Transaction]]:
    """`money_that_counts`, that of before the Filing Start included."""
    return (
        owned_transactions(user)
        .outerjoin(UploadBatch, Transaction.batch_id == UploadBatch.id)
        .where(
            Transaction.transaction_type.in_(types),
            Transaction.bank_state != BankState.REVERTED,
            IS_CONFIRMED,
        )
    )


def spread_payments(user: User) -> Select[tuple[Transaction]]:
    """A query over this user's Spread Payments, unexecuted. The confirmed
    ones that moved money, as above, but whenever they were made: the months
    one covers can go on after its Account's Filing Start. It always has a
    Category (`Transaction.spread_months`)."""
    return _whenever_made(user, CATEGORISABLE_TYPES).where(
        Transaction.spread_months.is_not(None)
    )


def without_category(user: User) -> Select[tuple[Transaction]]:
    """A query over this user's Transactions that count and have no Category,
    unexecuted, for the caller to say what of the transfers of a
    Reimbursement, which never have one."""
    return money_that_counts(user).where(Transaction.category_id.is_(None))


async def fileable_accounts(session: AsyncSession, user: User) -> set[UUID]:
    """The Accounts that have anything that can be filed, whenever it was made:
    one whose statements end before its Filing Start is still to have more. By
    the rows and not the Product, so a vault with only interest is not one."""
    result = await session.execute(
        _whenever_made(user, CATEGORISABLE_TYPES)
        .with_only_columns(Transaction.account_id)
        .distinct()
    )
    return set(result.scalars())


async def left_to_file(
    session: AsyncSession, user: User
) -> Select[tuple[Transaction]]:
    """A query over this user's Transactions that still need filing,
    unexecuted, for the caller to narrow or to count.

    Of the money that counts, what has no Category and is not a transfer of a
    settled Reimbursement: one that is not settled still has money to account
    for. What does not count can still be filed by hand.

    It is read from those facts, not from the Status column that mirrors
    them: a write path that forgot to restatus would otherwise hide a
    Transaction from the owner for good, and rows whose Status was once
    written by hand would never come back.
    """
    query = without_category(user)
    settled = await reimbursement_service.settled_ids(session, user)
    if settled:
        query = query.where(
            or_(
                Transaction.reimbursement_id.is_(None),
                Transaction.reimbursement_id.not_in(settled),
            )
        )
    return query


async def count_left_to_file(
    session: AsyncSession, user: User
) -> dict[UUID, int]:
    """How many Transactions each of this user's Accounts has left to file,
    zero included, closed Accounts too, in the order the Accounts are listed.
    A fixed number of queries, however many Accounts."""
    started = time.perf_counter()
    accounts = await owned_accounts(session, user)
    query = await left_to_file(session, user)
    result = await session.execute(
        query.with_only_columns(Transaction.account_id, func.count()).group_by(
            Transaction.account_id
        )
    )
    found = dict(result.tuples().all())
    counts = {account.id: found.get(account.id, 0) for account in accounts}
    logger.info(
        "filing.left.counted",
        accounts=len(counts),
        count=sum(counts.values()),
        duration_ms=elapsed_ms(started),
    )
    return counts
