"""Reading balances out of the database.

The split with `balance_calculator` is deliberate: everything here is I/O -
which rows count and who is allowed to see them - and everything there is
arithmetic. The rules worth protecting live on the pure side.
"""

import time
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

import structlog
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import BatchStatus, Currency, elapsed_ms
from app.core.exceptions import (
    AccountNotFoundError,
    BalanceCurrencyMismatchError,
)
from app.models import Account, Reconciliation, Transaction, UploadBatch, User
from app.services.balance_calculator import (
    BalanceFigures,
    compute_balance,
)

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class AccountBalance:
    """One account's figures, with what a reader needs to judge them."""

    account_id: UUID
    currency: Currency
    figures: BalanceFigures
    reconciled_through: date | None
    """How far this account's history has been checked against the bank. The
    honest limit on how far any statistic built on it can be trusted."""


CHAIN_ORDER = (
    Transaction.completed_date,
    Transaction.statement_position.asc().nulls_first(),
    Transaction.start_date,
    Transaction.occurrence,
)
"""The order a balance chain is written in.

By when the bank booked the row, which is what its own running figure is
ordered by. A tie - two rows booked in the same second - is broken by the
row's position in its statement, because the file is the only record of the
order the bank wrote them in. Breaking it by start date instead once swapped
such a pair, and the divergence report named a row with nothing wrong with it.

Rows with no position come first in a tie: the Opening Balance anchors the
chain, and a row imported before positions were kept has nothing better to
offer than the start date and occurrence that follow.

`balance_calculator.chain_key` is this same order in Python - what a
statement read without a database is sorted by. Change one, change the other.
"""

IS_CONFIRMED = or_(
    Transaction.batch_id.is_(None),
    UploadBatch.status == BatchStatus.CONFIRMED,
)
"""A row is history when it belongs to no batch - the Opening Balance is
entered by hand - or to a batch that has been confirmed."""


def _owned_transactions(user: User, account_id: UUID):
    """Rows of one account, scoped to its owner by the join.

    Somebody else's account and a non-existent one give the same empty
    answer, so an id cannot be probed through this.
    """
    return (
        select(Transaction)
        .join(Account, Transaction.account_id == Account.id)
        .outerjoin(UploadBatch, Transaction.batch_id == UploadBatch.id)
        .where(Account.user_id == user.id)
        .where(Transaction.account_id == account_id)
        .order_by(*CHAIN_ORDER)
    )


async def confirmed_transactions(
    session: AsyncSession, user: User, account_id: UUID
) -> list[Transaction]:
    """The account's confirmed history, in chain order. Draft rows excluded."""
    result = await session.execute(
        _owned_transactions(user, account_id).where(IS_CONFIRMED)
    )
    return list(result.scalars().all())


async def transactions_including_batch(
    session: AsyncSession, user: User, account_id: UUID, batch_id: UUID
) -> list[Transaction]:
    """The confirmed history plus one batch's rows, in chain order.

    This is what a Draft's figures are computed from: the point of a draft is
    to show the owner what the account *would* be worth, which is only
    meaningful on top of what it is already worth.
    """
    result = await session.execute(
        _owned_transactions(user, account_id).where(
            or_(IS_CONFIRMED, Transaction.batch_id == batch_id)
        )
    )
    return list(result.scalars().all())


async def latest_reconciliation(
    session: AsyncSession, account_id: UUID
) -> Reconciliation | None:
    result = await session.execute(
        select(Reconciliation)
        .where(Reconciliation.account_id == account_id)
        .order_by(Reconciliation.confirmed_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def reconciliation_history(
    session: AsyncSession, user: User, account_id: UUID
) -> list[Reconciliation]:
    """Most recent first. Raises if the account is not this user's."""
    await _require_account(session, user, account_id)
    result = await session.execute(
        select(Reconciliation)
        .where(Reconciliation.account_id == account_id)
        .order_by(Reconciliation.confirmed_at.desc())
    )
    records = list(result.scalars().all())
    logger.debug(
        "reconciliations.listed",
        account_id=str(account_id),
        count=len(records),
    )
    return records


async def _require_account(
    session: AsyncSession, user: User, account_id: UUID
) -> Account:
    result = await session.execute(
        select(Account).where(
            Account.user_id == user.id, Account.id == account_id
        )
    )
    account = result.scalar_one_or_none()
    if account is None:
        raise AccountNotFoundError(account_id=str(account_id))
    return account


async def get_account_balance(
    session: AsyncSession,
    user: User,
    account_id: UUID,
    as_of: date | None = None,
) -> AccountBalance:
    """What one account is confirmed to be worth, now or on a past day."""
    started = time.perf_counter()
    account = await _require_account(session, user, account_id)

    transactions = await confirmed_transactions(session, user, account_id)
    figures = compute_balance(transactions, as_of=as_of)
    reconciliation = await latest_reconciliation(session, account_id)
    reconciled_through = (
        reconciliation.reconciled_through.date()
        if reconciliation is not None
        and reconciliation.reconciled_through is not None
        else None
    )

    logger.info(
        "balance.computed",
        account_id=str(account_id),
        as_of=str(as_of) if as_of else None,
        transactions=len(transactions),
        booked=str(figures.booked),
        available=str(figures.available),
        duration_ms=elapsed_ms(started),
    )
    return AccountBalance(
        account_id=account_id,
        currency=account.currency,
        figures=figures,
        reconciled_through=reconciled_through,
    )


@dataclass(frozen=True, slots=True)
class TotalBalance:
    currency: Currency
    booked: Decimal
    available: Decimal
    computed_through: date | None
    accounts: list[AccountBalance]


async def get_total_balance(
    session: AsyncSession,
    user: User,
    account_ids: list[UUID],
    as_of: date | None = None,
) -> TotalBalance:
    """Add several accounts up. Refused, never converted, across currencies.

    Conversion is a later phase, and a wrong rate is worse than no answer:
    the whole point of this figure is that the owner can trust it.
    """
    started = time.perf_counter()
    # The same account named twice is one account. Without this the total
    # silently doubles it, which is precisely the kind of wrong number this
    # endpoint exists to never show. dict.fromkeys keeps the caller's order.
    unique_ids = list(dict.fromkeys(account_ids))
    balances = [
        await get_account_balance(session, user, account_id, as_of=as_of)
        for account_id in unique_ids
    ]

    currencies = {balance.currency for balance in balances}
    if len(currencies) > 1:
        error = BalanceCurrencyMismatchError(
            currencies=sorted(str(currency) for currency in currencies),
            account_ids=[str(account_id) for account_id in unique_ids],
        )
        logger.warning(
            "balance.total.rejected",
            duration_ms=elapsed_ms(started),
            **error.log_fields(),
        )
        raise error

    dates = [
        balance.figures.computed_through
        for balance in balances
        if balance.figures.computed_through is not None
    ]
    total = TotalBalance(
        currency=currencies.pop(),
        booked=sum(
            (balance.figures.booked for balance in balances), Decimal("0.00")
        ),
        available=sum(
            (balance.figures.available for balance in balances),
            Decimal("0.00"),
        ),
        computed_through=(
            as_of if as_of is not None else max(dates, default=None)
        ),
        accounts=balances,
    )
    logger.info(
        "balance.total.computed",
        accounts=len(balances),
        requested=len(account_ids),
        currency=str(total.currency),
        booked=str(total.booked),
        available=str(total.available),
        duration_ms=elapsed_ms(started),
    )
    return total
