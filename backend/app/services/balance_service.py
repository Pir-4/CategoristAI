"""Reading balances out of the database.

The split with `balance_calculator` is deliberate: everything here is I/O -
which rows count and who is allowed to see them - and everything there is
arithmetic. The rules worth protecting live on the pure side.
"""

import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

import structlog
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.core import BatchStatus, Currency, elapsed_ms
from app.core.exceptions import BalanceCurrencyMismatchError
from app.models import (
    Account,
    Reconciliation,
    Transaction,
    UploadBatch,
    User,
)
from app.services.balance_calculator import (
    BalanceFigures,
    newest_purchase_first,
    read_chain,
)
from app.services.bank_updates import with_updates
from app.services.missing_payments import with_answers
from app.services.ownership import (
    owned_account,
    owned_accounts,
    owned_transactions,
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

    has_history: bool
    """Whether anything says what the account is worth: a confirmed batch, or
    a row entered by hand, the Opening Balance. Without either the figures
    are zero because nothing is known yet. A confirmed batch counts even when
    it added no rows or only reverted ones: the owner compared that zero with
    their banking app and confirmed it."""


IS_CONFIRMED = or_(
    Transaction.batch_id.is_(None),
    UploadBatch.status == BatchStatus.CONFIRMED,
)
"""A row is history when it belongs to no batch - the Opening Balance is
entered by hand - or to a batch that has been confirmed."""


def _account_rows(user: User, account_ids: Sequence[UUID]):
    """Rows of these accounts, with their batch joined for `IS_CONFIRMED`.

    Somebody else's account and a non-existent one give the same empty
    answer: the query is scoped by `owned_transactions`.
    """
    return (
        owned_transactions(user)
        .outerjoin(UploadBatch, Transaction.batch_id == UploadBatch.id)
        .where(Transaction.account_id.in_(account_ids))
    )


async def _confirmed_transactions(
    session: AsyncSession, user: User, account_ids: Sequence[UUID]
) -> dict[UUID, list[Transaction]]:
    """The confirmed history of each of these accounts, in no particular
    order. Draft rows excluded; `read_chain` puts them in Balance Chain order.

    Without `raw_data`: the archived statement row is most of what a row
    weighs, and no figure is made from it.
    """
    result = await session.execute(
        _account_rows(user, account_ids)
        .where(IS_CONFIRMED)
        .options(defer(Transaction.raw_data))
    )
    histories: dict[UUID, list[Transaction]] = {
        account_id: [] for account_id in account_ids
    }
    for transaction in result.scalars():
        histories[transaction.account_id].append(transaction)
    return histories


async def account_history(
    session: AsyncSession, user: User, account_id: UUID
) -> list[Transaction]:
    """One Account's confirmed Transactions by Purchase Day, the newest first,
    as a banking app lists them. Raises AccountNotFoundError.

    The rows its Balance is counted from, and the reverted ones, which count
    in no figure. A Draft's are not here until it is confirmed.
    """
    started = time.perf_counter()
    await owned_account(session, user, account_id)
    histories = await _confirmed_transactions(session, user, [account_id])
    transactions = newest_purchase_first(histories[account_id])
    logger.info(
        "account.history.listed",
        count=len(transactions),
        duration_ms=elapsed_ms(started),
    )
    return transactions


async def transactions_including_batch(
    session: AsyncSession, user: User, account_id: UUID, batch_id: UUID
) -> list[Transaction]:
    """The confirmed history plus one batch's rows, in no particular order,
    with what the batch says of payments that were pending, and what the owner
    says of those it should have and does not.

    This is what a Draft's figures are computed from: the point of a draft is
    to show the owner what the account *would* be worth, which is only
    meaningful on top of what it is already worth.
    """
    result = await session.execute(
        _account_rows(user, [account_id]).where(
            or_(IS_CONFIRMED, Transaction.batch_id == batch_id)
        )
    )
    updated = await with_updates(session, batch_id, result.scalars())
    return await with_answers(session, batch_id, updated)


async def _latest_reconciliations(
    session: AsyncSession, account_ids: Sequence[UUID]
) -> dict[UUID, Reconciliation]:
    """The last Reconciliation of each account that has one. Only ever called
    with accounts resolved through `ownership`."""
    result = await session.execute(
        select(Reconciliation)
        .distinct(Reconciliation.account_id)
        .where(Reconciliation.account_id.in_(account_ids))
        .order_by(Reconciliation.account_id, Reconciliation.confirmed_at.desc())
    )
    return {record.account_id: record for record in result.scalars()}


async def reconciled_days(
    session: AsyncSession, accounts: Sequence[Account]
) -> dict[UUID, date]:
    """The day each of these Accounts is reconciled through. One with nothing
    confirmed yet, or nothing the bank has booked, is left out."""
    records = await _latest_reconciliations(
        session, [account.id for account in accounts]
    )
    return {
        account_id: record.reconciled_through.date()
        for account_id, record in records.items()
        if record.reconciled_through is not None
    }


async def reconciliation_history(
    session: AsyncSession, user: User, account_id: UUID
) -> list[Reconciliation]:
    """Most recent first. Raises if the account is not this user's."""
    await owned_account(session, user, account_id)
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


async def _read_balances(
    session: AsyncSession,
    user: User,
    accounts: Sequence[Account],
    as_of: date | None = None,
) -> tuple[list[AccountBalance], int]:
    """What each of these accounts is confirmed to be worth, in the order
    given, and how many rows that took. Two queries, however many accounts."""
    account_ids = [account.id for account in accounts]
    # The records before the rows: a batch confirmed between the two reads
    # then shows its rows without its record. The other way round, a record
    # without its rows would present a zero as confirmed.
    records = await _latest_reconciliations(session, account_ids)
    histories = await _confirmed_transactions(session, user, account_ids)

    balances = []
    for account in accounts:
        record = records.get(account.id)
        history = histories[account.id]
        balances.append(
            AccountBalance(
                account_id=account.id,
                currency=account.currency,
                figures=read_chain(history, as_of=as_of).figures,
                reconciled_through=(
                    record.reconciled_through.date()
                    if record is not None
                    and record.reconciled_through is not None
                    else None
                ),
                has_history=record is not None or bool(history),
            )
        )
    return balances, sum(map(len, histories.values()))


async def list_balances(
    session: AsyncSession, user: User
) -> list[AccountBalance]:
    """Every Account this user owns, closed ones included, each with what it
    is confirmed to be worth. Never added up: currencies differ."""
    started = time.perf_counter()
    accounts = await owned_accounts(session, user)
    balances, transactions = await _read_balances(session, user, accounts)
    logger.info(
        "balances.listed",
        count=len(balances),
        transactions=transactions,
        duration_ms=elapsed_ms(started),
    )
    return balances


async def get_account_balance(
    session: AsyncSession,
    user: User,
    account_id: UUID,
    as_of: date | None = None,
) -> AccountBalance:
    """What one account is confirmed to be worth, now or on a past day."""
    started = time.perf_counter()
    account = await owned_account(session, user, account_id)
    [balance], transactions = await _read_balances(
        session, user, [account], as_of=as_of
    )
    logger.info(
        "balance.computed",
        account_id=str(account_id),
        as_of=str(as_of) if as_of else None,
        transactions=transactions,
        booked=str(balance.figures.booked),
        available=str(balance.figures.available),
        duration_ms=elapsed_ms(started),
    )
    return balance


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
        raise BalanceCurrencyMismatchError(
            currencies=sorted(str(currency) for currency in currencies),
            account_ids=[str(account_id) for account_id in unique_ids],
        )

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
