"""Reimbursements: the transfers that paid someone back, and the purchases
they paid for (GLOSSARY: Reimbursement, Reimbursed Purchase; ADR-0005).

Every write that can move a group's totals follows one shape:

1. lock the Reimbursement row (`owned_reimbursement(for_update=True)`), so
   two concurrent writes cannot both pass the check on the same old totals;
2. ask `settlement.settle` about the group *as the change would leave it*,
   and refuse before writing anything;
3. apply the change and set every transfer's Status from that settlement
   (`_restatus`), in the same unit of work;
4. commit once, last.

The totals, the remainder and `settled` are never stored.
"""

import time
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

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
    owned_purchase,
    owned_reimbursement,
    owned_reimbursements,
    owned_transactions,
)
from app.services.settlement import Refusal, Settlement, settle, status_of

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class ReimbursementView:
    """One Reimbursement as a reader sees it, totals derived."""

    reimbursement: Reimbursement
    currency: Currency
    transfers: list[Transaction]
    purchases: list[ReimbursedPurchase]
    settlement: Settlement


@dataclass(slots=True)
class _Group:
    """A Reimbursement's rows as stored, loaded to be checked or changed."""

    reimbursement: Reimbursement
    transfers: list[Transaction]
    currencies: dict[UUID, Currency]
    purchases: list[ReimbursedPurchase]

    @property
    def currency(self) -> Currency:
        # Every transfer is in one currency (checked on joining), and a
        # Reimbursement always has a transfer, so the first one answers.
        return self.currencies[self.transfers[0].id]

    def settlement(self) -> Settlement:
        return settle(
            (t.amount for t in self.transfers),
            (p.amount for p in self.purchases),
        )

    def view(self) -> ReimbursementView:
        return ReimbursementView(
            reimbursement=self.reimbursement,
            currency=self.currency,
            transfers=self.transfers,
            purchases=self.purchases,
            settlement=self.settlement(),
        )


async def _load(session: AsyncSession, reimbursement: Reimbursement) -> _Group:
    """The group's transfers, with their Accounts' currency, and purchases."""
    rows = await session.execute(
        select(Transaction, Account.currency)
        .join(Account, Transaction.account_id == Account.id)
        .where(Transaction.reimbursement_id == reimbursement.id)
        .order_by(Transaction.start_date, Transaction.id)
    )
    transfers: list[Transaction] = []
    currencies: dict[UUID, Currency] = {}
    for transfer, currency in rows.tuples():
        transfers.append(transfer)
        currencies[transfer.id] = currency
    purchases = await session.execute(
        select(ReimbursedPurchase)
        .where(ReimbursedPurchase.reimbursement_id == reimbursement.id)
        .order_by(ReimbursedPurchase.date, ReimbursedPurchase.id)
    )
    return _Group(
        reimbursement=reimbursement,
        transfers=transfers,
        currencies=currencies,
        purchases=list(purchases.scalars().all()),
    )


def _require(
    reimbursement_id: UUID,
    transfer_amounts: Iterable[Decimal],
    purchase_amounts: Iterable[Decimal],
) -> Settlement:
    """The settlement check: the group as a change would leave it, refused
    if it may not be in that shape."""
    settlement = settle(transfer_amounts, purchase_amounts)
    match settlement.refusal:
        case Refusal.NO_TRANSFERS:
            raise ReimbursementLastTransferError(
                reimbursement_id=str(reimbursement_id)
            )
        case Refusal.PURCHASES_EXCEED_TRANSFERS:
            raise ReimbursementPurchasesExceedTransfersError(
                reimbursement_id=str(reimbursement_id),
                transfers_total=str(settlement.transferred),
                purchases_total=str(settlement.purchased),
            )
    return settlement


def _restatus(transfers: Iterable[Transaction], settlement: Settlement) -> None:
    """Set each transfer's Status from the group's settlement."""
    for transfer in transfers:
        transfer.status = status_of(
            has_category=transfer.category_id is not None,
            settled=settlement.settled,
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
    """The transfers a request names, in its order, locked until commit so
    two groups cannot take the same transfer at once. Somebody else's
    Transaction answers like a missing one."""
    result = await session.execute(
        owned_transactions(user)
        .outerjoin(UploadBatch, Transaction.batch_id == UploadBatch.id)
        .add_columns(Account.currency, IS_CONFIRMED)
        .where(Transaction.id.in_(transaction_ids))
        .with_for_update(of=Transaction)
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


def _check_joinable(candidate: _Candidate, currency: Currency) -> None:
    """Refuse a transfer that cannot stand for money paid back into a group
    held in `currency` (spec: eligibility of a transfer).

    The kind comes first, as a 422: nothing could change to make income or
    an incoming transfer acceptable. Then the states, as 409s, each with its
    own code, so the owner fixes the right thing.
    """
    transfer = candidate.transfer
    context = {"transaction_id": str(transfer.id)}
    outgoing = transfer.amount < 0
    if (
        transfer.transaction_type is not TransactionType.EXTERNAL_TRANSFER
        or not outgoing
    ):
        raise ReimbursementTransferWrongKindError(
            **context,
            transaction_type=str(transfer.transaction_type),
            outgoing=outgoing,
        )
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


def _log_done(event: str, group: _Group, started: float, **fields) -> None:
    """The one lifecycle line every write ends with. Totals are logged as
    strings, as the Balance's figures are; purchase text never is."""
    settlement = group.settlement()
    logger.info(
        event,
        reimbursement_id=str(group.reimbursement.id),
        transfers=len(group.transfers),
        purchases=len(group.purchases),
        remainder=str(settlement.remainder),
        settled=settlement.settled,
        duration_ms=elapsed_ms(started),
        **fields,
    )


# --------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------


async def get_reimbursement(
    session: AsyncSession, user: User, reimbursement_id: UUID
) -> ReimbursementView:
    reimbursement = await owned_reimbursement(session, user, reimbursement_id)
    return (await _load(session, reimbursement)).view()


async def list_reimbursements(
    session: AsyncSession, user: User, *, settled: bool | None = None
) -> list[ReimbursementView]:
    """This user's Reimbursements, newest first; only the settled or the
    unsettled ones when asked. `settled` is derived, so the filter runs on
    the computed views rather than in SQL."""
    result = await session.execute(
        owned_reimbursements(user).order_by(
            Reimbursement.created_at.desc(), Reimbursement.id
        )
    )
    views = [
        (await _load(session, reimbursement)).view()
        for reimbursement in result.scalars().all()
    ]
    if settled is not None:
        views = [v for v in views if v.settlement.settled is settled]
    logger.debug("reimbursements.listed", count=len(views), settled=settled)
    return views


async def settled_ids(session: AsyncSession, user: User) -> set[UUID]:
    """The ids of this user's settled Reimbursements, for a query over
    Transactions to leave their transfers out.

    Settled is read by `settle`, from every transfer and purchase of each
    group, as everywhere else: summing in SQL would be a second definition
    of it. Two queries for all of the user's groups, which a household
    counts in dozens.
    """
    groups = owned_reimbursements(user).with_only_columns(Reimbursement.id)
    transfers: defaultdict[UUID, list[Decimal]] = defaultdict(list)
    purchases: defaultdict[UUID, list[Decimal]] = defaultdict(list)
    rows = await session.execute(
        groups.add_columns(Transaction.amount).join(
            Transaction, Transaction.reimbursement_id == Reimbursement.id
        )
    )
    for reimbursement_id, amount in rows.tuples():
        transfers[reimbursement_id].append(amount)
    rows = await session.execute(
        groups.add_columns(ReimbursedPurchase.amount).join(
            ReimbursedPurchase,
            ReimbursedPurchase.reimbursement_id == Reimbursement.id,
        )
    )
    for reimbursement_id, amount in rows.tuples():
        purchases[reimbursement_id].append(amount)
    return {
        reimbursement_id
        for reimbursement_id, transfer_amounts in transfers.items()
        if settle(transfer_amounts, purchases[reimbursement_id]).settled
    }


# --------------------------------------------------------------------------
# Transfers
# --------------------------------------------------------------------------


async def create_reimbursement(
    session: AsyncSession, user: User, data: ReimbursementCreate
) -> ReimbursementView:
    """Group one or more of the user's outgoing transfers. A new group has
    no purchases, so it is unsettled and its transfers uncategorised."""
    started = time.perf_counter()
    # A repeated id is the same transfer, not a second payment.
    transfer_ids = list(dict.fromkeys(data.transfer_ids))
    logger.info(
        "reimbursement.create.started",
        transfers=len(transfer_ids),
        has_note=data.note is not None,
    )
    candidates = await _candidates(session, user, transfer_ids)
    # The first transfer sets the group's currency; the rest must match.
    for candidate in candidates:
        _check_joinable(candidate, candidates[0].currency)
    transfers = [candidate.transfer for candidate in candidates]

    reimbursement = Reimbursement(user_id=user.id, note=data.note)
    session.add(reimbursement)
    await session.flush()
    settlement = _require(reimbursement.id, (t.amount for t in transfers), ())
    for transfer in transfers:
        transfer.reimbursement_id = reimbursement.id
    _restatus(transfers, settlement)
    await session.commit()
    # created_at is set by the database and was not loaded by the flush.
    await session.refresh(reimbursement)

    group = await _load(session, reimbursement)
    _log_done("reimbursement.created", group, started)
    return group.view()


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
    reimbursement = await owned_reimbursement(
        session, user, reimbursement_id, for_update=True
    )
    group = await _load(session, reimbursement)
    [candidate] = await _candidates(session, user, [transaction_id])
    _check_joinable(candidate, group.currency)
    transfer = candidate.transfer

    settlement = _require(
        reimbursement.id,
        [*(t.amount for t in group.transfers), transfer.amount],
        (p.amount for p in group.purchases),
    )
    transfer.reimbursement_id = reimbursement.id
    _restatus([*group.transfers, transfer], settlement)
    await session.commit()

    group = await _load(session, reimbursement)
    _log_done("reimbursement.transfer.added", group, started)
    return group.view()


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
    reimbursement = await owned_reimbursement(
        session, user, reimbursement_id, for_update=True
    )
    group = await _load(session, reimbursement)
    leaving = next((t for t in group.transfers if t.id == transaction_id), None)
    if leaving is None:
        # The path names a transfer that is not in this group.
        raise TransactionNotFoundError(transaction_id=str(transaction_id))
    staying = [t for t in group.transfers if t.id != transaction_id]

    settlement = _require(
        reimbursement.id,
        (t.amount for t in staying),
        (p.amount for p in group.purchases),
    )
    _release(leaving)
    _restatus(staying, settlement)
    await session.commit()

    group = await _load(session, reimbursement)
    _log_done(
        "reimbursement.transfer.removed",
        group,
        started,
        transaction_id=str(transaction_id),
    )
    return group.view()


async def check_transfer_edit(
    session: AsyncSession,
    user: User,
    reimbursement_id: UUID,
    transfer: Transaction,
    amount: Decimal,
) -> None:
    """The settlement check for `PATCH /transactions/{id}` on a transfer in a
    Reimbursement, called before the edit is applied; the caller commits.

    Refused when the new amount would leave the purchases above the
    transfers. Otherwise sets every transfer's Status from the group as the
    edit leaves it, this one's included: a grouped transfer's Status is the
    group's, whatever else the edit touched.
    """
    reimbursement = await owned_reimbursement(
        session, user, reimbursement_id, for_update=True
    )
    group = await _load(session, reimbursement)
    settlement = _require(
        reimbursement.id,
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
    reimbursement = await owned_reimbursement(
        session, user, reimbursement_id, for_update=True
    )
    group = await _load(session, reimbursement)
    for transfer in group.transfers:
        _release(transfer)
    await session.flush()
    await session.execute(
        delete(ReimbursedPurchase).where(
            ReimbursedPurchase.reimbursement_id == reimbursement.id
        )
    )
    await session.delete(reimbursement)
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
    reimbursement = await owned_reimbursement(
        session, user, reimbursement_id, for_update=True
    )
    group = await _load(session, reimbursement)
    await usable_category(session, user, data.category_id)

    settlement = _require(
        reimbursement.id,
        (t.amount for t in group.transfers),
        [*(p.amount for p in group.purchases), data.amount],
    )
    purchase = ReimbursedPurchase(
        reimbursement_id=reimbursement.id, **data.model_dump()
    )
    session.add(purchase)
    _restatus(group.transfers, settlement)
    await session.commit()

    group = await _load(session, reimbursement)
    _log_done(
        "reimbursement.purchase.added",
        group,
        started,
        purchase_id=str(purchase.id),
    )
    return group.view()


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
    reimbursement = await owned_reimbursement(
        session, user, reimbursement_id, for_update=True
    )
    purchase = await owned_purchase(
        session, user, reimbursement_id, purchase_id
    )
    group = await _load(session, reimbursement)

    category_id = changes.get("category_id")
    if category_id is not None and category_id != purchase.category_id:
        await usable_category(session, user, category_id)
    amount = changes.get("amount", purchase.amount)
    settlement = _require(
        reimbursement.id,
        (t.amount for t in group.transfers),
        (amount if p.id == purchase.id else p.amount for p in group.purchases),
    )
    for key, value in changes.items():
        setattr(purchase, key, value)
    _restatus(group.transfers, settlement)
    await session.commit()

    group = await _load(session, reimbursement)
    _log_done(
        "reimbursement.purchase.updated", group, started, fields=sorted(changes)
    )
    return group.view()


async def delete_purchase(
    session: AsyncSession, user: User, reimbursement_id: UUID, purchase_id: UUID
) -> ReimbursementView:
    """Remove a purchase entered by mistake. Never exceeds the transfers,
    but unsettles a settled group."""
    started = time.perf_counter()
    logger.info(
        "reimbursement.purchase.delete.started", purchase_id=str(purchase_id)
    )
    reimbursement = await owned_reimbursement(
        session, user, reimbursement_id, for_update=True
    )
    purchase = await owned_purchase(
        session, user, reimbursement_id, purchase_id
    )
    group = await _load(session, reimbursement)

    settlement = _require(
        reimbursement.id,
        (t.amount for t in group.transfers),
        (p.amount for p in group.purchases if p.id != purchase.id),
    )
    await session.delete(purchase)
    _restatus(group.transfers, settlement)
    await session.commit()

    group = await _load(session, reimbursement)
    _log_done(
        "reimbursement.purchase.deleted",
        group,
        started,
        purchase_id=str(purchase_id),
    )
    return group.view()
