"""The Statistics page read out of the database.

The split with `statistics_calculator` is that of the Balance: which money
counts and who may see it is here, all arithmetic is there. Nothing is stored
(ADR-0001) and nothing is locked.
"""

import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

import structlog
from sqlalchemy import Select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import Currency, TransactionType, elapsed_ms
from app.models import Account, Transaction, User
from app.schemas import StatisticsQuery, StatisticsSwitches
from app.services.category_group_service import list_groups
from app.services.category_service import list_categories
from app.services.filing_service import left_to_file, money_that_counts
from app.services.ownership import owned_accounts
from app.services.statistics_calculator import (
    Money,
    PeriodFigures,
    Shown,
    read_period,
)
from app.services.statistics_periods import year_of

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Statistics:
    """One period, with what the page around the figures needs."""

    figures: PeriodFigures

    currency: Currency | None
    """What the figures are in; None for a user with no Account."""

    currencies: list[Currency]
    """Those of the user's Accounts, in the order of the Accounts."""

    anything_filed: bool
    """Whether any money that counts has a Category, in any period and
    currency. Until then the page has nothing to show."""


async def read_statistics(
    session: AsyncSession, user: User, query: StatisticsQuery, today: date
) -> Statistics:
    """The figures of the current year. A fixed number of queries, however
    many Accounts and Categories."""
    started = time.perf_counter()
    accounts = await owned_accounts(session, user)
    currencies = list(dict.fromkeys(each.currency for each in accounts))
    currency = _currency_shown(query, currencies)
    money = await _read_money(session, user)
    figures = read_period(
        money,
        await _read_shown(session, user, accounts, currency, query),
        year_of(today),
        today,
        filed_from=_filed_from(accounts, money),
    )
    logger.info(
        "statistics.computed",
        first=str(figures.period.first),
        last=str(figures.period.last),
        accounts=len(accounts),
        hidden_accounts=len(query.hidden_account_id),
        hidden_categories=len(query.hidden_category_id),
        count=len(money),
        duration_ms=elapsed_ms(started),
    )
    return Statistics(
        figures=figures,
        currency=currency,
        currencies=currencies,
        anything_filed=any(piece.category_id is not None for piece in money),
    )


def _currency_shown(
    query: StatisticsQuery, currencies: Sequence[Currency]
) -> Currency | None:
    """The one asked for, or the first. One the user has no Account in is
    ignored: a bookmark outlives a deleted Account."""
    if query.currency in currencies:
        return query.currency
    return next(iter(currencies), None)


def _filed_from(
    accounts: Sequence[Account], money: Sequence[Money]
) -> date | None:
    """The day the user files from, over every Account, shown or not: the
    earliest Filing Start, or, when none has one, the first money that can be
    filed. None while there is nothing to file."""
    starts = [each.filing_start for each in accounts if each.filing_start]
    return min(
        starts or [each.day for each in money if not each.is_interest],
        default=None,
    )


async def _read_shown(
    session: AsyncSession,
    user: User,
    accounts: Sequence[Account],
    currency: Currency | None,
    switches: StatisticsSwitches,
) -> Shown:
    """Closed Accounts and archived Categories included: the past keeps its
    figures. What is switched off is taken out of the user's own, so an id
    that is not one of them changes nothing."""
    categories = await list_categories(session, user, include_archived=True)
    return Shown(
        accounts=[
            each
            for each in accounts
            if each.currency == currency
            and each.id not in switches.hidden_account_id
        ],
        categories=[
            each
            for each in categories
            if each.id not in switches.hidden_category_id
        ],
        groups=await list_groups(session, user),
    )


async def _read_money(session: AsyncSession, user: User) -> list[Money]:
    """All the money of this user that counts, in every currency and period.
    Each source is a reader of its own, and no piece is in two of them."""
    return [
        *await _filed(session, user),
        *await _not_filed(session, user),
        *await _interest(session, user),
    ]


async def _filed(session: AsyncSession, user: User) -> list[Money]:
    return await _pieces(
        session,
        money_that_counts(user).where(Transaction.category_id.is_not(None)),
    )


async def _not_filed(session: AsyncSession, user: User) -> list[Money]:
    """Without the transfers of a Reimbursement: their full amounts would
    count again what its purchases account for."""
    query = await left_to_file(session, user)
    return await _pieces(
        session, query.where(Transaction.reimbursement_id.is_(None))
    )


async def _interest(session: AsyncSession, user: User) -> list[Money]:
    """By the type of the row, not the Product of its Account: a row the
    parser took for income is filed like any other."""
    return await _pieces(
        session,
        money_that_counts(user, {TransactionType.INTEREST}),
        is_interest=True,
    )


async def _pieces(
    session: AsyncSession,
    transactions: Select[tuple[Transaction]],
    *,
    is_interest: bool = False,
) -> list[Money]:
    """Transactions as money, read as columns: a row's `raw_data` is most of
    what it weighs. The fee is money spent, as in the Balance."""
    rows = await session.execute(
        transactions.with_only_columns(
            Transaction.start_date,
            Transaction.amount - Transaction.fee,
            Transaction.account_id,
            Transaction.category_id,
        )
    )
    return [
        Money(
            day=start.date(),
            amount=amount,
            account_id=account_id,
            category_id=category_id,
            is_interest=is_interest,
        )
        for start, amount, account_id, category_id in rows.tuples()
    ]
