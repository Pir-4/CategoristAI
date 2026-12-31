"""The Statistics page read out of the database.

The split with `statistics_calculator` is that of the Balance: which money
counts and who may see it is here, all arithmetic is there. Nothing is stored
(ADR-0001) and nothing is locked.
"""

import time
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

import structlog
from sqlalchemy import Select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.core import (
    Currency,
    EntryKind,
    Scale,
    TransactionType,
    elapsed_ms,
)
from app.models import (
    Account,
    ReimbursedPurchase,
    Spread,
    Transaction,
    User,
)
from app.schemas import (
    ComparisonQuery,
    StatisticsEntriesQuery,
    StatisticsQuery,
    StatisticsSwitches,
)
from app.services import statistics_calculator
from app.services.balance_calculator import newest_purchase_first
from app.services.balance_service import reconciled_days
from app.services.category_group_service import list_groups
from app.services.category_service import list_categories
from app.services.filing_service import (
    fileable_accounts,
    money_that_counts,
    spread_payments,
    without_category,
)
from app.services.ownership import (
    owned_accounts,
    owned_purchases,
    owned_transactions,
)
from app.services.reimbursement_service import list_reimbursements
from app.services.statistics_calculator import (
    Cell,
    Money,
    PeriodFigures,
    Shown,
    read_period,
    read_reach,
)
from app.services.statistics_comparison import (
    CheckedThrough,
    Comparison,
    DataThrough,
    compare_month,
    read_data_through,
)
from app.services.statistics_periods import Reach, Span

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class Statistics:
    """One period, with what the page around the figures needs."""

    figures: PeriodFigures

    previous: date | None
    next: date | None
    """A day of the period before and of the one after; None where the pages
    end."""

    currency: Currency | None
    """What the figures are in; None for a user with no Account."""

    currencies: list[Currency]
    """Those of the user's Accounts, in the order of the Accounts."""

    anything_filed: bool
    """Whether any money that counts has a Category, in any period and
    currency. Until then the page has nothing to show."""

    data_through: DataThrough


@dataclass(frozen=True, slots=True)
class MonthComparison:
    comparison: Comparison
    currency: Currency | None
    """As in `Statistics`."""


async def read_statistics(
    session: AsyncSession, user: User, query: StatisticsQuery, today: date
) -> Statistics:
    """The figures of one period. A fixed number of queries, however many
    Accounts and Categories."""
    started = time.perf_counter()
    basis = await _read_basis(session, user, query, today)
    checked = await _read_checked(session, user, basis.accounts)
    data_through = read_data_through(basis.shown.accounts, checked)
    period = basis.reach.period(query.scale, query.day)
    figures = read_period(
        basis.money,
        basis.shown,
        period,
        today,
        filed_from=basis.reach.first,
        data_through=data_through.day,
    )
    logger.info(
        "statistics.computed",
        scale=str(period.scale),
        first=str(period.first),
        last=str(period.last),
        accounts=len(basis.accounts),
        **_switched(query),
        count=len(basis.money),
        duration_ms=elapsed_ms(started),
    )
    return Statistics(
        figures=figures,
        previous=basis.reach.before(period),
        next=basis.reach.after(period),
        currency=basis.currency,
        currencies=basis.currencies,
        anything_filed=any(
            piece.category_id is not None for piece in basis.money
        ),
        data_through=data_through,
    )


@dataclass(frozen=True, slots=True)
class EntryView:
    """One piece of the money behind a figure, with the rows it was read
    from."""

    money: Money
    amount: Decimal
    """Signed as the figure is."""

    whole: Decimal | None
    """Of a part of a Spread Payment: all of it, signed likewise."""

    transaction: Transaction
    purchase: ReimbursedPurchase | None


async def read_entries(
    session: AsyncSession,
    user: User,
    query: StatisticsEntriesQuery,
    today: date,
) -> list[EntryView]:
    """What one figure is made of, the newest first. Found among the same
    money the figures are, and only then read as the rows they are."""
    started = time.perf_counter()
    basis = await _read_basis(session, user, query, today)
    entries = statistics_calculator.read_entries(
        basis.money,
        basis.shown,
        Cell(
            row=query.row,
            span=Span(first=query.first, last=query.last),
            kind=query.kind,
            group_id=query.group_id,
            category_id=query.category_id,
        ),
        today,
        filed_from=basis.reach.first,
    )
    transactions = await _transactions(
        session, user, {each.money.transaction_id for each in entries}
    )
    purchases = await _purchases(
        session,
        user,
        {each.money.purchase_id for each in entries if each.money.purchase_id},
    )
    views = [
        EntryView(
            money=each.money,
            amount=each.amount,
            whole=each.whole,
            transaction=transactions[each.money.transaction_id],
            purchase=(
                purchases[each.money.purchase_id]
                if each.money.purchase_id
                else None
            ),
        )
        for each in entries
    ]
    # Of one day, as an Account's history has them.
    place = {id_: index for index, id_ in enumerate(transactions)}
    views.sort(key=lambda each: place[each.transaction.id])
    views.sort(key=lambda each: each.money.day, reverse=True)
    logger.info(
        "statistics.entries.listed",
        row=str(query.row),
        first=str(query.first),
        last=str(query.last),
        **_switched(query),
        count=len(views),
        duration_ms=elapsed_ms(started),
    )
    return views


async def _transactions(
    session: AsyncSession, user: User, ids: Collection[UUID]
) -> dict[UUID, Transaction]:
    """By id, in the order of an Account's history."""
    if not ids:
        return {}
    rows = await session.execute(
        owned_transactions(user)
        .where(Transaction.id.in_(ids))
        .options(defer(Transaction.raw_data))
    )
    return {each.id: each for each in newest_purchase_first(rows.scalars())}


async def _purchases(
    session: AsyncSession, user: User, ids: Collection[UUID]
) -> dict[UUID, ReimbursedPurchase]:
    if not ids:
        return {}
    rows = await session.execute(
        owned_purchases(user).where(ReimbursedPurchase.id.in_(ids))
    )
    return {each.id: each for each in rows.scalars()}


async def read_comparison(
    session: AsyncSession, user: User, query: ComparisonQuery, today: date
) -> MonthComparison:
    """One month against a Typical Month, made of the same money and with the
    same switches as its figures. A fixed number of queries."""
    started = time.perf_counter()
    basis = await _read_basis(session, user, query, today)
    comparison = compare_month(
        basis.money,
        basis.shown,
        # The month `read_statistics` shows for the same day.
        basis.reach.period(Scale.MONTH, query.day).first,
        today,
        await _read_checked(session, user, basis.accounts),
    )
    logger.info(
        "statistics.compared",
        first=str(comparison.month.first),
        last=str(comparison.month.last),
        compared_to=str(comparison.compared_to),
        full_months=len(comparison.full_months),
        left_out_months=len(comparison.left_out),
        accounts=len(basis.accounts),
        **_switched(query),
        count=len(basis.money),
        duration_ms=elapsed_ms(started),
    )
    return MonthComparison(comparison=comparison, currency=basis.currency)


@dataclass(frozen=True, slots=True)
class _Basis:
    """What every answer of the page is made from."""

    accounts: Sequence[Account]
    """All the user's: `shown` has those of one currency."""

    currencies: list[Currency]
    currency: Currency | None
    """Both as in `Statistics`."""

    money: list[Money]
    shown: Shown
    reach: Reach


async def _read_basis(
    session: AsyncSession, user: User, switches: StatisticsSwitches, today: date
) -> _Basis:
    """The same for every answer, so that no two parts of the page can go by
    different money."""
    accounts = await owned_accounts(session, user)
    currencies = list(dict.fromkeys(each.currency for each in accounts))
    currency = _currency_shown(switches, currencies)
    money = await _read_money(session, user, accounts, switches)
    return _Basis(
        accounts=accounts,
        currencies=currencies,
        currency=currency,
        money=money,
        shown=await _read_shown(session, user, accounts, currency, switches),
        reach=read_reach(accounts, money, today),
    )


def _switched(switches: StatisticsSwitches) -> dict[str, int | bool]:
    """The choices of the page, as fields of its events."""
    return {
        "hidden_accounts": len(switches.hidden_account_id),
        "hidden_categories": len(switches.hidden_category_id),
        "spread": switches.spread,
    }


def _currency_shown(
    query: StatisticsSwitches, currencies: Sequence[Currency]
) -> Currency | None:
    """The one asked for, or the first. One the user has no Account in is
    ignored: a bookmark outlives a deleted Account."""
    if query.currency in currencies:
        return query.currency
    return next(iter(currencies), None)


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


async def _read_checked(
    session: AsyncSession, user: User, accounts: Sequence[Account]
) -> CheckedThrough:
    """The Accounts with something to file, and how far each was checked."""
    fileable = await fileable_accounts(session, user)
    days = await reconciled_days(session, accounts)
    return {account_id: days.get(account_id) for account_id in fileable}


async def _read_money(
    session: AsyncSession,
    user: User,
    accounts: Sequence[Account],
    switches: StatisticsSwitches,
) -> list[Money]:
    """All the money of this user that counts, in every currency and period.
    Each source is a reader of its own, and no piece is in two of them."""
    return [
        *await _filed(session, user, spread=switches.spread),
        *await _not_filed(session, user),
        *await _interest(session, user),
        *await _reimbursed(session, user, {each.id: each for each in accounts}),
    ]


async def _filed(
    session: AsyncSession, user: User, *, spread: bool
) -> list[Money]:
    """With `spread`, a payment that covers several months is to be read by
    its parts, and one from before the Filing Start is there too: the
    calculator leaves out the days that do not count."""
    filed = money_that_counts(user).where(Transaction.category_id.is_not(None))
    if not spread:
        return await _pieces(session, filed)
    return [
        *await _pieces(
            session, filed.where(Transaction.spread_months.is_(None))
        ),
        *await _pieces(session, spread_payments(user), spread=True),
    ]


async def _not_filed(session: AsyncSession, user: User) -> list[Money]:
    """Without the transfers of a Reimbursement, which are `_reimbursed`'s:
    their full amounts would count its purchases again."""
    return await _pieces(
        session,
        without_category(user).where(Transaction.reimbursement_id.is_(None)),
    )


async def _interest(session: AsyncSession, user: User) -> list[Money]:
    """By the type of the row, not the Product of its Account: a row the
    parser took for income is filed like any other."""
    return await _pieces(
        session,
        money_that_counts(user, {TransactionType.INTEREST}),
        is_interest=True,
    )


async def _reimbursed(
    session: AsyncSession, user: User, accounts: Mapping[UUID, Account]
) -> list[Money]:
    """Each Reimbursement as what was bought: every purchase in its Category
    on its own date, and what is not accounted for yet, without one, on the
    day of the earliest transfer.

    All of it is money of the Account that transfer was made from, and counts
    from its Filing Start on: a purchase names no Account of its own.
    """
    money = []
    for view in await list_reimbursements(session, user):
        earliest = view.transfers[0]
        start = accounts[earliest.account_id].filing_start
        # Costs are positive; money out is not.
        pieces = [
            Money(
                day=each.date,
                amount=-each.amount,
                account_id=earliest.account_id,
                category_id=each.category_id,
                transaction_id=earliest.id,
                kind=EntryKind.PURCHASE,
                purchase_id=each.id,
                paid_back=earliest.start_date.date(),
            )
            for each in view.purchases
        ]
        if not view.settlement.settled:
            pieces.append(
                Money(
                    day=earliest.start_date.date(),
                    amount=-view.settlement.remainder,
                    account_id=earliest.account_id,
                    category_id=None,
                    transaction_id=earliest.id,
                    kind=EntryKind.REMAINDER,
                )
            )
        money += [
            piece for piece in pieces if start is None or piece.day >= start
        ]
    return money


async def _pieces(
    session: AsyncSession,
    transactions: Select[tuple[Transaction]],
    *,
    is_interest: bool = False,
    spread: bool = False,
) -> list[Money]:
    """Transactions as money, read as columns: a row's `raw_data` is most of
    what it weighs. The fee is money spent, as in the Balance. `spread` says
    that they are Spread Payments, to be read by their parts."""
    rows = await session.execute(
        transactions.with_only_columns(
            Transaction.id,
            Transaction.start_date,
            Transaction.amount - Transaction.fee,
            Transaction.account_id,
            Transaction.category_id,
            Transaction.spread_months,
            Transaction.spread_first_month,
        )
    )
    return [
        Money(
            day=start.date(),
            amount=amount,
            account_id=account_id,
            category_id=category_id,
            transaction_id=id_,
            is_interest=is_interest,
            spread=(
                Spread(months, first_month)
                if spread and months is not None and first_month is not None
                else None
            ),
        )
        for (
            id_,
            start,
            amount,
            account_id,
            category_id,
            months,
            first_month,
        ) in rows.tuples()
    ]
