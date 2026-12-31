"""The names external transfers carry, which the owner picks Aliases from, and
what a change of an Account's Aliases does to the transfers already saved
(ADR-0004, amendment).

`list_names` only counts: whether a name is the owner's Account or a friend
is not in a statement, so nothing is guessed from it. The owner can say a
name is no Account of theirs (`mark_outside`), which decides about no
transfer: it only tells the page what not to offer.

`preview_aliases` tells and `apply_aliases` does. Both ask `_effect_of`, so
what the owner was shown is what happens, unless something changed between
the two: the write decides again from what it reads under its lock.

The rule is `internal_transfers`, the one a statement is read by. It reads
the merchant as it is stored, an owner's correction included. A transfer's
type itself is nobody's to edit, so there is no choice of the owner's to
overwrite.
"""

import hashlib
import time
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import (
    Uuid,
    and_,
    any_,
    delete,
    func,
    literal,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import Institution, TransactionType, elapsed_ms
from app.core.exceptions import (
    AliasTransferCategorisedError,
    AliasTransferInReimbursementError,
)
from app.models import Account, Category, OutsideName, Transaction, User
from app.schemas import (
    AliasAgreement,
    AliasConflicts,
    AliasConflictTransfer,
    AliasNameCount,
    AliasPreviewResponse,
    TransferNameResponse,
    can_be_alias,
)
from app.services.institution_parser import (
    fits_alias_pattern,
    names_other_end,
)
from app.services.internal_transfers import other_end_names, transfer_type
from app.services.ownership import (
    owned_account,
    owned_batch,
    owned_transactions,
)
from app.services.settlement import status_of

logger = structlog.get_logger(__name__)

MAX_LISTED_TRANSFERS = 100
"""How many conflicting transfers are named one by one; the count beside
them is always exact. One Alias can catch a whole history."""


@dataclass(frozen=True, slots=True)
class _Transfer:
    """What deciding about one saved transfer takes. A few columns rather
    than the row: there are thousands, and `raw_data` is most of each."""

    id: UUID
    account_id: UUID
    institution: Institution
    batch_id: UUID | None
    merchant: str
    transaction_type: TransactionType
    category_id: UUID | None
    reimbursement_id: UUID | None


@dataclass(frozen=True, slots=True)
class _Effect:
    """The transfers whose type a change of Aliases moves, each way."""

    to_internal: list[_Transfer] = field(default_factory=list)
    to_external: list[_Transfer] = field(default_factory=list)

    # Only becoming internal can conflict: that is the type which carries no
    # Category and joins no Reimbursement. No transfer is in both lists.

    @property
    def categorised(self) -> list[UUID]:
        return [t.id for t in self.to_internal if t.category_id is not None]

    @property
    def categorised_fingerprint(self) -> str | None:
        """Changes whenever the owner's agreement would cover something else:
        another transfer, or the same one under another Category."""
        filing = sorted(
            f"{t.id}:{t.category_id}"
            for t in self.to_internal
            if t.category_id is not None
        )
        if not filing:
            return None
        # A digest of its own, in full: this one is compared, and the short
        # `fingerprint` the logs use is free to change with them.
        return hashlib.sha256(",".join(filing).encode()).hexdigest()

    @property
    def in_reimbursement(self) -> list[UUID]:
        return [
            t.id for t in self.to_internal if t.reimbursement_id is not None
        ]


async def _aliases_by_account(
    session: AsyncSession, user: User
) -> dict[UUID, list[str]]:
    """The Aliases of all the user's Accounts, closed ones included.

    Columns, not Accounts: read after a lock they are what the database
    holds now, never what this session loaded before it waited.
    """
    result = await session.execute(
        select(Account.id, Account.aliases).where(Account.user_id == user.id)
    )
    return dict(result.tuples().all())


def _same(stored: Collection[str], wanted: Collection[str]) -> bool:
    """Whether two lists claim the same names. Order and repeats say
    nothing: any one of them matching is enough."""
    return set(stored) == set(wanted)


async def _saved_transfers(
    session: AsyncSession, user: User
) -> list[_Transfer]:
    """Every transfer on the user's Accounts, Drafts' rows included."""
    result = await session.execute(
        owned_transactions(user)
        .where(
            Transaction.transaction_type.in_(
                (
                    TransactionType.INTERNAL_TRANSFER,
                    TransactionType.EXTERNAL_TRANSFER,
                )
            )
        )
        .with_only_columns(
            Transaction.id,
            Transaction.account_id,
            Account.institution,
            Transaction.batch_id,
            Transaction.merchant,
            Transaction.transaction_type,
            Transaction.category_id,
            Transaction.reimbursement_id,
        )
    )
    return [_Transfer(*row) for row in result.tuples()]


async def _naming_other_end(
    session: AsyncSession, transfers: list[_Transfer]
) -> list[_Transfer]:
    """The transfers whose type the Aliases decide, out of internal ones.

    The rest are internal because their statement can hold no other kind,
    such as the rows of a vault's own export. The bank's module tells the
    two apart by the archived row. One file is all in one format, so one row
    of each batch answers for the others.
    """

    def batch(transfer: _Transfer) -> UUID:
        # A row from before batches were kept answers for itself.
        return transfer.batch_id or transfer.id

    samples = {batch(transfer): transfer for transfer in transfers}
    result = await session.execute(
        select(Transaction.id, Transaction.raw_data).where(
            _among(transfer.id for transfer in samples.values())
        )
    )
    archived = dict(result.tuples().all())
    # A preview holds no lock, so a Draft may be discarded between the two
    # queries: its rows are left out.
    naming = {
        key
        for key, sample in samples.items()
        if sample.id in archived
        and names_other_end(sample.institution, archived[sample.id])
    }
    return [transfer for transfer in transfers if batch(transfer) in naming]


def _among(ids: Iterable[UUID]):
    """`Transaction.id` is one of `ids`. One array rather than `IN`, which
    sends a parameter for each id, and a statement holds 32767 at most."""
    return Transaction.id == any_(literal(list(ids), ARRAY(Uuid)))


async def _effect_of(
    session: AsyncSession,
    user: User,
    account_id: UUID | None,
    aliases: Collection[str],
) -> _Effect:
    """What giving the Account exactly these Aliases does. `account_id` is
    None for one that does not exist yet.

    Every saved transfer is decided against the complete set of names as it
    will be, so a transfer another Account still names stays internal. A
    list that claims the same names as before is no change and does nothing.
    """
    stored: dict[UUID | None, Collection[str]] = {
        **await _aliases_by_account(session, user)
    }
    if _same(stored.get(account_id, ()), aliases):
        return _Effect()
    return await _decide(session, user, {**stored, account_id: aliases})


async def _decide(
    session: AsyncSession,
    user: User,
    aliases: Mapping[UUID | None, Collection[str]],
) -> _Effect:
    transfers = await _saved_transfers(session, user)
    names = {
        own: other_end_names(own, aliases)
        for own in {transfer.account_id for transfer in transfers}
    }
    to_internal: list[_Transfer] = []
    to_external: list[_Transfer] = []
    for transfer in transfers:
        decided = transfer_type(transfer.merchant, names[transfer.account_id])
        if decided is transfer.transaction_type:
            continue
        if decided is TransactionType.INTERNAL_TRANSFER:
            to_internal.append(transfer)
        else:
            to_external.append(transfer)
    if to_external:
        to_external = await _naming_other_end(session, to_external)
    return _Effect(to_internal, to_external)


async def aliases_change(
    session: AsyncSession, user: User, account_id: UUID, aliases: list[str]
) -> bool:
    """Whether giving an Account these Aliases changes which ones exist.

    For a caller to ask before it takes any lock: an edit that sends the
    same names back needs neither the locks nor `apply_aliases`. Then it
    must leave the stored list alone, as another edit may replace it
    meanwhile. An Account that is not the user's has no Aliases here.
    """
    stored = await _aliases_by_account(session, user)
    return not _same(stored.get(account_id, ()), aliases)


def _covers(agreement: AliasAgreement | None, effect: _Effect) -> bool:
    """Whether the owner agreed to clear the Categories in the way.

    An agreement given on a preview holds for what that preview listed. What
    was filed since then was never shown, and is not erased unseen.
    """
    return (
        agreement is not None
        and agreement.clear_categories
        and agreement.categorised_fingerprint
        in (None, effect.categorised_fingerprint)
    )


async def apply_aliases(
    session: AsyncSession,
    user: User,
    account_id: UUID | None,
    aliases: list[str],
    agreement: AliasAgreement | None = None,
) -> None:
    """Re-decide every saved transfer as if the Account had these Aliases.

    The caller holds `lock_accounts`, stores the list itself and commits.
    `account_id` is None for an Account about to be created; an empty list
    stands for one about to be deleted.

    Refused, with nothing written, when a transfer that would become internal
    belongs to a Reimbursement, or has a Category `agreement` does not cover.
    The Reimbursement is answered first: no agreement gets past it.

    A name given to the Account is no longer an Outside Name: the owner has
    changed their mind.
    """
    started = time.perf_counter()
    effect = await _effect_of(session, user, account_id, aliases)
    if effect.in_reimbursement:
        raise AliasTransferInReimbursementError(
            **_named(effect.in_reimbursement)
        )
    if effect.categorised and not _covers(agreement, effect):
        raise AliasTransferCategorisedError(**_named(effect.categorised))

    # Only the names this change adds. One the Account had before may be
    # marked too: in its own statements its own Alias is somebody else.
    stored = await _aliases_by_account(session, user)
    had = stored.get(account_id, []) if account_id is not None else []
    if given := set(aliases) - set(had):
        await _forget_outside(session, user, given)

    unfiled = status_of(has_category=False, settled=False)
    if effect.to_internal:
        await session.execute(
            update(Transaction)
            .where(_among(transfer.id for transfer in effect.to_internal))
            .values(
                transaction_type=TransactionType.INTERNAL_TRANSFER,
                category_id=None,
                spread_months=None,
                spread_first_month=None,
                status=unfiled,
            )
        )
    if effect.to_external:
        await session.execute(
            update(Transaction)
            .where(_among(transfer.id for transfer in effect.to_external))
            .values(
                transaction_type=TransactionType.EXTERNAL_TRANSFER,
                status=unfiled,
            )
        )
    logger.info(
        "aliases.applied",
        to_internal=len(effect.to_internal),
        to_external=len(effect.to_external),
        categories_cleared=len(effect.categorised),
        duration_ms=elapsed_ms(started),
    )


async def _forget_outside(
    session: AsyncSession, user: User, names: Collection[str]
) -> int:
    """Take back the owner's word about these names; how many it was given
    about."""
    result = await session.execute(
        delete(OutsideName)
        .where(OutsideName.user_id == user.id, OutsideName.name.in_(names))
        .returning(OutsideName.name)
    )
    return len(result.all())


async def mark_outside(
    session: AsyncSession, user: User, name: str, *, is_outside: bool
) -> None:
    """Remember that a name is not one of the user's Accounts, or forget it.

    Saying the same again changes nothing. The name is not looked for among
    the transfers: a Draft carrying it may be discarded a moment before, and
    a mark on a name nobody uses is never seen.
    """
    if is_outside:
        result = await session.execute(
            insert(OutsideName)
            .values(user_id=user.id, name=name)
            .on_conflict_do_nothing()
            .returning(OutsideName.name)
        )
        changed = len(result.all())
    else:
        changed = await _forget_outside(session, user, [name])
    await session.commit()
    # Not the name: it is often a person's.
    logger.info(
        "aliases.name.marked", is_outside=is_outside, changed=bool(changed)
    )


def _named(ids: list[UUID]) -> dict[str, Any]:
    """The transfers in the way, as a refusal's context."""
    return {
        "transaction_ids": [str(i) for i in ids[:MAX_LISTED_TRANSFERS]],
        "total": len(ids),
    }


def _by_name(transfers: list[_Transfer]) -> list[AliasNameCount]:
    """The names, the most frequent first, then by the alphabet."""
    counts = Counter(transfer.merchant for transfer in transfers)
    return [
        AliasNameCount(name=name, transfers=count)
        for name, count in sorted(
            counts.items(), key=lambda item: (-item[1], item[0])
        )
    ]


async def _conflicts(
    session: AsyncSession, user: User, ids: list[UUID]
) -> AliasConflicts:
    if not ids:
        return AliasConflicts(total=0, transfers=[])
    result = await session.execute(
        owned_transactions(user)
        .outerjoin(Category, Transaction.category_id == Category.id)
        .where(_among(ids))
        .order_by(Transaction.completed_date.desc(), Transaction.id)
        .limit(MAX_LISTED_TRANSFERS)
        .with_only_columns(
            Transaction.id,
            Transaction.account_id,
            Transaction.completed_date,
            Transaction.amount,
            Account.currency,
            Transaction.merchant,
            Category.name.label("category_name"),
            Transaction.reimbursement_id,
        )
    )
    return AliasConflicts(
        total=len(ids),
        transfers=[AliasConflictTransfer(**row) for row in result.mappings()],
    )


async def preview_aliases(
    session: AsyncSession,
    user: User,
    account_id: UUID | None,
    aliases: list[str],
) -> AliasPreviewResponse:
    """What `apply_aliases` would do now, writing and locking nothing.

    Raises AccountNotFoundError for an Account that is not the user's.
    """
    started = time.perf_counter()
    if account_id is not None:
        await owned_account(session, user, account_id)
    effect = await _effect_of(session, user, account_id, aliases)
    preview = AliasPreviewResponse(
        to_internal=_by_name(effect.to_internal),
        to_external=_by_name(effect.to_external),
        categorised=await _conflicts(session, user, effect.categorised),
        categorised_fingerprint=effect.categorised_fingerprint,
        in_reimbursement=await _conflicts(
            session, user, effect.in_reimbursement
        ),
    )
    logger.info(
        "aliases.previewed",
        alias_count=len(aliases),
        to_internal=len(effect.to_internal),
        to_external=len(effect.to_external),
        categorised=preview.categorised.total,
        in_reimbursement=preview.in_reimbursement.total,
        duration_ms=elapsed_ms(started),
    )
    return preview


async def list_names(
    session: AsyncSession, user: User, batch_id: UUID | None = None
) -> list[TransferNameResponse]:
    """The names the user's external transfers carry, Drafts' rows included,
    the most frequent first, then by the alphabet. Given a batch, only its
    own transfers are looked at and counted.

    Derived on every call, so a name an Alias has claimed is simply not here.
    An Outside Name is, and says so: the owner may take it back.
    Raises BatchNotFoundError for a batch that is not the user's.
    """
    started = time.perf_counter()
    query = owned_transactions(user).where(
        Transaction.transaction_type == TransactionType.EXTERNAL_TRANSFER
    )
    if batch_id is not None:
        await owned_batch(session, user, batch_id)
        query = query.where(Transaction.batch_id == batch_id)
    transfers = func.count()
    result = await session.execute(
        query.outerjoin(
            OutsideName,
            and_(
                OutsideName.user_id == user.id,
                OutsideName.name == Transaction.merchant,
            ),
        )
        # At most one mark a name, so the join repeats no transfer.
        .group_by(Transaction.merchant, OutsideName.name)
        .order_by(transfers.desc(), Transaction.merchant)
        .with_only_columns(
            Transaction.merchant,
            transfers,
            func.array_agg(Transaction.account_id.distinct()),
            func.array_agg(Account.institution.distinct()),
            func.bool_and(
                or_(
                    Transaction.category_id.is_not(None),
                    Transaction.reimbursement_id.is_not(None),
                )
            ),
            OutsideName.name.is_not(None),
        )
    )
    names = [
        TransferNameResponse(
            name=name,
            transfers=count,
            account_ids=account_ids,
            fits_bank_pattern=any(
                fits_alias_pattern(institution, name)
                for institution in institutions
            ),
            all_filed=all_filed,
            can_be_alias=can_be_alias(name),
            is_outside=is_outside,
        )
        for (
            name,
            count,
            account_ids,
            institutions,
            all_filed,
            is_outside,
        ) in result.tuples()
    ]
    logger.info(
        "aliases.names.listed",
        names=len(names),
        outside=sum(each.is_outside for each in names),
        transfers=sum(each.transfers for each in names),
        duration_ms=elapsed_ms(started),
    )
    return names
