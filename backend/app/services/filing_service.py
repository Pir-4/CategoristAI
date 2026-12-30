"""What is left to file: the Transactions the user is still to give a Category.

One rule, `left_to_file`, stands behind both the list of an Account and the
number beside it, so the two cannot disagree. A new condition goes there and
nowhere else.
"""

import time
from uuid import UUID

import structlog
from sqlalchemy import Select, func, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import CATEGORISABLE_TYPES, BankState, elapsed_ms
from app.models import Account, Transaction, UploadBatch, User
from app.services import reimbursement_service
from app.services.balance_service import IS_CONFIRMED
from app.services.ownership import owned_accounts, owned_transactions

logger = structlog.get_logger(__name__)


async def left_to_file(
    session: AsyncSession, user: User
) -> Select[tuple[Transaction]]:
    """A query over this user's Transactions that still need filing,
    unexecuted, for the caller to narrow or to count.

    A fileable type (`CATEGORISABLE_TYPES`) in the confirmed history, no
    Category, and not a transfer of a settled Reimbursement: one that is not
    settled still has money to account for. A Draft's rows may yet be thrown
    away with it. What was made before its Account's Filing Start is not asked
    about: by the Purchase Day, since the bank may book it days later. A
    REVERTED Transaction never moved money (GLOSSARY: Bank State), so it is no
    to-do work. Both can still be filed by hand.

    It is read from those facts, not from the Status column that mirrors
    them: a write path that forgot to restatus would otherwise hide a
    Transaction from the owner for good, and rows whose Status was once
    written by hand would never come back.
    """
    query = (
        owned_transactions(user)
        .outerjoin(UploadBatch, Transaction.batch_id == UploadBatch.id)
        .where(
            Transaction.transaction_type.in_(CATEGORISABLE_TYPES),
            Transaction.bank_state != BankState.REVERTED,
            Transaction.category_id.is_(None),
            IS_CONFIRMED,
            # The day itself is in: compared with a moment, it is its midnight.
            or_(
                Account.filing_start.is_(None),
                Transaction.start_date >= Account.filing_start,
            ),
        )
    )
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
