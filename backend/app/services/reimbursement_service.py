"""Reimbursements: the transfers that paid someone back, and the purchases
they paid for (GLOSSARY: Reimbursement, Reimbursed Purchase; ADR-0005).

Every write that can move a group's totals follows one shape:

1. lock the Reimbursement row and read the group (`_locked`), so two
   concurrent writes cannot both pass the check on the same old totals;
2. ask `settlement.settle` about the group *as the change would leave it*
   (`_check_settlement`), and refuse before writing anything;
3. apply the change and set every transfer's Status from that settlement
   (`_restatus`), in the same unit of work;
4. commit once, last, and answer with the group as it now reads
   (`_commit_and_read`).

A write that brings a transfer in locks its Account before all of this: what
may join depends on facts other writes change under that lock.

The totals, the remainder and `settled` are never stored.
"""

import datetime as dt
import time
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import assert_never
from uuid import UUID

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from app.core import BankState, Currency, TransactionType, elapsed_ms
from app.core.exceptions import (
    ReimbursementCurrencyMismatchError,
    ReimbursementLastTransferError,
    ReimbursementPurchasesExceedTransfersError,
    ReimbursementTransferAlreadyFiledError,
    ReimbursementTransferAlreadyGroupedError,
    ReimbursementTransferNotConfirmedError,
    ReimbursementTransferNotFoundError,
    ReimbursementTransferRevertedError,
    ReimbursementTransferWrongKindError,
    TransactionNotFoundError,
)
from app.models import (
    Account,
    ReimbursedPurchase,
    Reimbursement,
    Transaction,
    UploadBatch,
    User,
)
from app.schemas import (
    PurchaseCreate,
    PurchaseUpdate,
    ReimbursementCreate,
)
from app.services.balance_service import IS_CONFIRMED
from app.services.category_service import usable_category
from app.services.ownership import (
    lock_accounts_of,
    owned_purchase,
    owned_reimbursement,
    owned_reimbursements,
    owned_transactions,
)
from app.services.settlement import Refusal, Settlement, settle, status_of

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class ReimbursementView:
    """One Reimbursement as stored, its totals derived: what a reader is
    shown, and what a write checks its change against."""

    reimbursement: Reimbursement
    currency: Currency
    """The transfers' currency, which the purchases are in: one for the
    whole group, checked on joining."""
    transfers: list[Transaction]
    """The earliest first."""
    purchases: list[ReimbursedPurchase]
    settlement: Settlement
    """As the group stands, not as a pending change would leave it."""


async def _views(
    session: AsyncSession, reimbursements: list[Reimbursement]
) -> list[ReimbursementView]:
    """Each Reimbursement with its transfers, their Accounts' currency, and
    its purchases: two queries however many groups are asked for.

    Without `raw_data`: the archived statement row is most of what a row
    weighs, and nothing about a group is read from it.
    """
    ids = [reimbursement.id for reimbursement in reimbursements]
    if not ids:
        return []
    # Keyed as the column is typed; every row selected has a group.
    transfers: defaultdict[UUID | None, list[Transaction]] = defaultdict(list)
    currencies: dict[UUID | None, Currency] = {}
    rows = await session.execute(
        select(Transaction, Account.currency)
        .join(Account, Transaction.account_id == Account.id)
        .where(Transaction.reimbursement_id.in_(ids))
        .order_by(Transaction.start_date, Transaction.id)
        .options(defer(Transaction.raw_data))
    )
    for transfer, currency in rows.tuples():
        transfers[transfer.reimbursement_id].append(transfer)
        currencies.setdefault(transfer.reimbursement_id, currency)
    purchases: defaultdict[UUID, list[ReimbursedPurchase]] = defaultdict(list)
    rows = await session.execute(
        select(ReimbursedPurchase)
        .where(ReimbursedPurchase.reimbursement_id.in_(ids))
        .order_by(ReimbursedPurchase.date, ReimbursedPurchase.id)
    )
    for purchase in rows.scalars():
        purchases[purchase.reimbursement_id].append(purchase)
    return [
        ReimbursementView(
            reimbursement=reimbursement,
            # A Reimbursement always has a transfer, so a KeyError here is
            # a broken invariant and fails loud.
            currency=currencies[reimbursement.id],
            transfers=transfers[reimbursement.id],
            purchases=purchases[reimbursement.id],
            settlement=settle(
                (t.amount for t in transfers[reimbursement.id]),
                (p.amount for p in purchases[reimbursement.id]),
            ),
        )
        for reimbursement in reimbursements
    ]


async def _owned_views(
    session: AsyncSession, user: User
) -> list[ReimbursementView]:
    """Every Reimbursement of this user's, newest first."""
    result = await session.execute(
        owned_reimbursements(user).order_by(
            Reimbursement.created_at.desc(), Reimbursement.id
        )
    )
    return await _views(session, list(result.scalars().all()))


async def _locked(
    session: AsyncSession, user: User, reimbursement_id: UUID
) -> ReimbursementView:
    """One of this user's Reimbursements, its row locked until the caller
    commits, read with its transfers and purchases. Every write that can
    move the totals starts here."""
    reimbursement = await owned_reimbursement(
        session, user, reimbursement_id, for_update=True
    )
    [view] = await _views(session, [reimbursement])
    return view


def _check_settlement(
    reimbursement_id: UUID | None,
    transfer_amounts: Iterable[Decimal],
    purchase_amounts: Iterable[Decimal],
) -> Settlement:
    """The settlement check: the group as a change would leave it, refused
    if it may not be in that shape, its settlement otherwise. The id is None
    for a group that is still to be created."""
    settlement = settle(transfer_amounts, purchase_amounts)
    context = (
        {}
        if reimbursement_id is None
        else {"reimbursement_id": str(reimbursement_id)}
    )
    match settlement.refusal:
        case Refusal.NO_TRANSFERS:
            raise ReimbursementLastTransferError(**context)
        case Refusal.PURCHASES_EXCEED_TRANSFERS:
            raise ReimbursementPurchasesExceedTransfersError(
                **context,
                transfers_total=str(settlement.transferred),
                purchases_total=str(settlement.purchased),
            )
        case None:
            pass
        case _:
            # A new Refusal fails the type check here until it is mapped to
            # its typed error, instead of being let through as allowed.
            assert_never(settlement.refusal)
    return settlement


def _restatus(transfers: Iterable[Transaction], settlement: Settlement) -> None:
    """Set each transfer's Status from the group's settlement."""
    for transfer in transfers:
        transfer.status = status_of(
            has_category=transfer.category_id is not None,
            settled=settlement.settled,
        )


def _purchase(
    reimbursement_id: UUID,
    data: PurchaseCreate,
    transfers: Iterable[Transaction],
) -> ReimbursedPurchase:
    """The purchase a request lists. Without a day it counts on the Purchase
    Day of the earliest transfer: the owner files weekly, so today could be
    another week or month than the one the money was spent in."""
    day: dt.date = data.date or min(t.start_date for t in transfers).date()
    return ReimbursedPurchase(
        reimbursement_id=reimbursement_id,
        **data.model_dump(exclude={"date"}),
        date=day,
    )


def _release(transfer: Transaction) -> None:
    """Take a transfer out of its group: an ordinary transfer again."""
    transfer.reimbursement_id = None
    transfer.status = status_of(
        has_category=transfer.category_id is not None, settled=False
    )


@dataclass(frozen=True, slots=True)
class _Candidate:
    """A transfer a request offers to a group, with the facts that decide
    whether it may join."""

    transfer: Transaction
    currency: Currency
    confirmed: bool


async def _candidates(
    session: AsyncSession, user: User, transaction_ids: list[UUID]
) -> list[_Candidate]:
    """The transfers a request names, in its order. Somebody else's
    Transaction answers like a missing one.

    The caller holds their Accounts (`lock_accounts_of`), so until it commits
    no other group can take the same transfer, no Category can be put on it
    and no Alias can make it internal.
    """
    result = await session.execute(
        owned_transactions(user)
        .outerjoin(UploadBatch, Transaction.batch_id == UploadBatch.id)
        .add_columns(Account.currency, IS_CONFIRMED)
        .where(Transaction.id.in_(transaction_ids))
    )
    found = {
        transfer.id: _Candidate(transfer, currency, confirmed)
        for transfer, currency, confirmed in result.tuples()
    }
    for transaction_id in transaction_ids:
        if transaction_id not in found:
            raise ReimbursementTransferNotFoundError(
                transaction_id=str(transaction_id)
            )
    return [found[transaction_id] for transaction_id in transaction_ids]


def _check_kind(transfer: Transaction, amount: Decimal) -> None:
    """Refuse what cannot stand for money paid back: anything but an
    outgoing external transfer, at `amount` (spec: eligibility of a
    transfer). A 422: nothing about its state could change to make it
    acceptable.

    Checked on joining, and again on every edit of a grouped transfer's
    amount: a transfer edited to zero or incoming would pay back nothing,
    and could make an empty group read as settled.
    """
    outgoing = amount < 0
    if (
        transfer.transaction_type is not TransactionType.EXTERNAL_TRANSFER
        or not outgoing
    ):
        raise ReimbursementTransferWrongKindError(
            transaction_id=str(transfer.id),
            transaction_type=str(transfer.transaction_type),
            outgoing=outgoing,
        )


def _check_joinable(candidate: _Candidate, currency: Currency) -> None:
    """Refuse a transfer that cannot stand for money paid back into a group
    held in `currency` (spec: eligibility of a transfer).

    The kind comes first, as a 422. Then the states, as 409s, each with its
    own code, so the owner fixes the right thing.
    """
    transfer = candidate.transfer
    _check_kind(transfer, transfer.amount)
    context = {"transaction_id": str(transfer.id)}
    if not candidate.confirmed:
        # A Draft can be discarded, which would delete the transfer from
        # under the group (ADR-0005).
        raise ReimbursementTransferNotConfirmedError(
            **context, batch_id=str(transfer.batch_id)
        )
    if transfer.bank_state is BankState.REVERTED:
        raise ReimbursementTransferRevertedError(**context)
    if transfer.reimbursement_id is not None:
        raise ReimbursementTransferAlreadyGroupedError(
            **context, reimbursement_id=str(transfer.reimbursement_id)
        )
    if transfer.category_id is not None:
        raise ReimbursementTransferAlreadyFiledError(
            **context, category_id=str(transfer.category_id)
        )
    if candidate.currency is not currency:
        raise ReimbursementCurrencyMismatchError(
            **context,
            currency=str(candidate.currency),
            reimbursement_currency=str(currency),
        )


async def _commit_and_read(
    session: AsyncSession,
    reimbursement: Reimbursement,
    event: str,
    started: float,
    **fields,
) -> ReimbursementView:
    """Commit the write, read the group back as it now stands, and log the
    one lifecycle line every write ends with. The last call of each write.

    Totals are logged as strings, as the Balance's figures are; purchase
    text never is.
    """
    await session.commit()
    [view] = await _views(session, [reimbursement])
    logger.info(
        event,
        reimbursement_id=str(reimbursement.id),
        transfers=len(view.transfers),
        purchases=len(view.purchases),
        remainder=str(view.settlement.remainder),
        settled=view.settlement.settled,
        duration_ms=elapsed_ms(started),
        **fields,
    )
    return view


# --------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------


async def get_reimbursement(
    session: AsyncSession, user: User, reimbursement_id: UUID
) -> ReimbursementView:
    reimbursement = await owned_reimbursement(session, user, reimbursement_id)
    [view] = await _views(session, [reimbursement])
    return view


async def list_reimbursements(
    session: AsyncSession, user: User, *, settled: bool | None = None
) -> list[ReimbursementView]:
    """This user's Reimbursements, newest first; only the settled or the
    unsettled ones when asked. `settled` is derived, so the filter runs on
    the computed views rather than in SQL."""
    views = await _owned_views(session, user)
    if settled is not None:
        views = [v for v in views if v.settlement.settled is settled]
    logger.debug("reimbursements.listed", count=len(views), settled=settled)
    return views


async def settled_ids(session: AsyncSession, user: User) -> set[UUID]:
    """The ids of this user's settled Reimbursements, for a query over
    Transactions to leave their transfers out.

    Settled is read by `settle`, from every transfer and purchase of each
    group, as everywhere else: summing in SQL would be a second definition
    of it. Three queries for all of the user's groups, which a household
    counts in dozens.
    """
    return {
        view.reimbursement.id
        for view in await _owned_views(session, user)
        if view.settlement.settled
    }


# --------------------------------------------------------------------------
# Transfers
# --------------------------------------------------------------------------


async def create_reimbursement(
    session: AsyncSession, user: User, data: ReimbursementCreate
) -> ReimbursementView:
    """Group one or more of the user's outgoing transfers, with the first
    purchases if any are given: a refused one leaves no group behind, which
    would block filing its transfers directly."""
    started = time.perf_counter()
    # A repeated id is the same transfer, not a second payment.
    transfer_ids = list(dict.fromkeys(data.transfer_ids))
    logger.info(
        "reimbursement.create.started",
        transfers=len(transfer_ids),
        purchases=len(data.purchases),
        has_note=data.note is not None,
    )
    await lock_accounts_of(session, user, transfer_ids)
    candidates = await _candidates(session, user, transfer_ids)
    # The first transfer sets the group's currency; the rest must match.
    for candidate in candidates:
        _check_joinable(candidate, candidates[0].currency)
    transfers = [candidate.transfer for candidate in candidates]
    for category_id in {purchase.category_id for purchase in data.purchases}:
        await usable_category(session, user, category_id)
    settlement = _check_settlement(
        None,
        (t.amount for t in transfers),
        (p.amount for p in data.purchases),
    )

    reimbursement = Reimbursement(user_id=user.id, note=data.note)
    session.add(reimbursement)
    await session.flush()
    # created_at is set by the database and was not loaded by the flush.
    await session.refresh(reimbursement)
    for transfer in transfers:
        transfer.reimbursement_id = reimbursement.id
    session.add_all(
        _purchase(reimbursement.id, purchase, transfers)
        for purchase in data.purchases
    )
    _restatus(transfers, settlement)
    return await _commit_and_read(
        session, reimbursement, "reimbursement.created", started
    )


async def add_transfer(
    session: AsyncSession,
    user: User,
    reimbursement_id: UUID,
    transaction_id: UUID,
) -> ReimbursementView:
    """Add a top-up: a transfer that made up a shortfall joins the group.
    More money paid back never exceeds the purchases, but it can unsettle
    a settled group."""
    started = time.perf_counter()
    logger.info(
        "reimbursement.transfer.add.started", transaction_id=str(transaction_id)
    )
    # The Account before the Reimbursement, the order `PATCH /transactions`
    # takes them in.
    await lock_accounts_of(session, user, [transaction_id])
    group = await _locked(session, user, reimbursement_id)
    [candidate] = await _candidates(session, user, [transaction_id])
    _check_joinable(candidate, group.currency)
    transfer = candidate.transfer

    settlement = _check_settlement(
        reimbursement_id,
        [*(t.amount for t in group.transfers), transfer.amount],
        (p.amount for p in group.purchases),
    )
    transfer.reimbursement_id = reimbursement_id
    _restatus([*group.transfers, transfer], settlement)
    return await _commit_and_read(
        session, group.reimbursement, "reimbursement.transfer.added", started
    )


async def remove_transfer(
    session: AsyncSession,
    user: User,
    reimbursement_id: UUID,
    transaction_id: UUID,
) -> ReimbursementView:
    """Take a transfer picked by mistake out of the group. Refused when it
    is the last one, or when the purchases would then exceed the rest."""
    started = time.perf_counter()
    logger.info(
        "reimbursement.transfer.remove.started",
        transaction_id=str(transaction_id),
    )
    group = await _locked(session, user, reimbursement_id)
    leaving = next((t for t in group.transfers if t.id == transaction_id), None)
    if leaving is None:
        # The path names a transfer that is not in this group.
        raise TransactionNotFoundError(transaction_id=str(transaction_id))
    staying = [t for t in group.transfers if t.id != transaction_id]

    settlement = _check_settlement(
        reimbursement_id,
        (t.amount for t in staying),
        (p.amount for p in group.purchases),
    )
    _release(leaving)
    _restatus(staying, settlement)
    return await _commit_and_read(
        session,
        group.reimbursement,
        "reimbursement.transfer.removed",
        started,
        transaction_id=str(transaction_id),
    )


async def check_transfer_edit(
    session: AsyncSession,
    user: User,
    reimbursement_id: UUID,
    transfer: Transaction,
    amount: Decimal,
) -> None:
    """The settlement check for `PATCH /transactions/{id}` on a transfer in a
    Reimbursement, called before the edit is applied; the caller commits.

    Refused when the new amount is not outgoing, as on joining, or would
    leave the purchases above the transfers. Otherwise sets every
    transfer's Status from the group as the edit leaves it, this one's
    included: a grouped transfer's Status is the group's, whatever else the
    edit touched.
    """
    _check_kind(transfer, amount)
    group = await _locked(session, user, reimbursement_id)
    settlement = _check_settlement(
        reimbursement_id,
        (amount if t.id == transfer.id else t.amount for t in group.transfers),
        (p.amount for p in group.purchases),
    )
    _restatus(group.transfers, settlement)


async def dissolve_reimbursement(
    session: AsyncSession, user: User, reimbursement_id: UUID
) -> None:
    """Delete the group and its purchases; its transfers become ordinary
    uncategorised transfers again."""
    started = time.perf_counter()
    logger.info("reimbursement.dissolve.started")
    group = await _locked(session, user, reimbursement_id)
    for transfer in group.transfers:
        _release(transfer)
    await session.flush()
    await session.execute(
        delete(ReimbursedPurchase).where(
            ReimbursedPurchase.reimbursement_id == reimbursement_id
        )
    )
    await session.delete(group.reimbursement)
    await session.commit()
    logger.info(
        "reimbursement.dissolved",
        reimbursement_id=str(reimbursement_id),
        transfers_freed=len(group.transfers),
        purchases_deleted=len(group.purchases),
        duration_ms=elapsed_ms(started),
    )


# --------------------------------------------------------------------------
# Purchases
# --------------------------------------------------------------------------


async def add_purchase(
    session: AsyncSession,
    user: User,
    reimbursement_id: UUID,
    data: PurchaseCreate,
) -> ReimbursementView:
    started = time.perf_counter()
    logger.info(
        "reimbursement.purchase.add.started", category_id=str(data.category_id)
    )
    group = await _locked(session, user, reimbursement_id)
    await usable_category(session, user, data.category_id)

    settlement = _check_settlement(
        reimbursement_id,
        (t.amount for t in group.transfers),
        [*(p.amount for p in group.purchases), data.amount],
    )
    purchase = _purchase(reimbursement_id, data, group.transfers)
    session.add(purchase)
    _restatus(group.transfers, settlement)
    return await _commit_and_read(
        session,
        group.reimbursement,
        "reimbursement.purchase.added",
        started,
        purchase_id=str(purchase.id),
    )


async def update_purchase(
    session: AsyncSession,
    user: User,
    reimbursement_id: UUID,
    purchase_id: UUID,
    data: PurchaseUpdate,
) -> ReimbursementView:
    """Correct a purchase. A new Category obeys the same rules as on a
    Transaction; the one it already holds may be sent back unchanged even
    once archived."""
    started = time.perf_counter()
    changes = data.changes()
    logger.info("reimbursement.purchase.update.started", fields=sorted(changes))
    group = await _locked(session, user, reimbursement_id)
    purchase = await owned_purchase(
        session, user, reimbursement_id, purchase_id
    )

    category_id = changes.get("category_id")
    if category_id is not None and category_id != purchase.category_id:
        await usable_category(session, user, category_id)
    amount = changes.get("amount", purchase.amount)
    settlement = _check_settlement(
        reimbursement_id,
        (t.amount for t in group.transfers),
        (amount if p.id == purchase.id else p.amount for p in group.purchases),
    )
    for key, value in changes.items():
        setattr(purchase, key, value)
    _restatus(group.transfers, settlement)
    return await _commit_and_read(
        session,
        group.reimbursement,
        "reimbursement.purchase.updated",
        started,
        fields=sorted(changes),
    )


async def delete_purchase(
    session: AsyncSession, user: User, reimbursement_id: UUID, purchase_id: UUID
) -> ReimbursementView:
    """Remove a purchase entered by mistake. Never exceeds the transfers,
    but unsettles a settled group."""
    started = time.perf_counter()
    logger.info(
        "reimbursement.purchase.delete.started", purchase_id=str(purchase_id)
    )
    group = await _locked(session, user, reimbursement_id)
    purchase = await owned_purchase(
        session, user, reimbursement_id, purchase_id
    )

    settlement = _check_settlement(
        reimbursement_id,
        (t.amount for t in group.transfers),
        (p.amount for p in group.purchases if p.id != purchase.id),
    )
    await session.delete(purchase)
    _restatus(group.transfers, settlement)
    return await _commit_and_read(
        session,
        group.reimbursement,
        "reimbursement.purchase.deleted",
        started,
        purchase_id=str(purchase_id),
    )
