"""What a user owns, and nothing else.

Every row a request reaches by id belongs to some user, and a caller may only
ever see their own. That rule lives here, once: each lookup joins up to the
owning user and answers "not found" for somebody else's row exactly as it
does for a row that does not exist, so an id cannot be probed to learn that
it is real.

A lookup by id either returns the row or raises its typed not-found error.
There is no None-returning variant: the caller would only turn None into the
same error, and every copy of that translation is a place to forget it.
"""

from collections.abc import Sequence
from uuid import UUID

import structlog
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    AccountNotFoundError,
    BatchNotFoundError,
    CategoryGroupNotFoundError,
    CategoryNotFoundError,
    ReimbursedPurchaseNotFoundError,
    ReimbursementNotFoundError,
    TransactionNotFoundError,
)
from app.models import (
    Account,
    Category,
    CategoryGroup,
    ReimbursedPurchase,
    Reimbursement,
    Transaction,
    UploadBatch,
    User,
)
from app.services.institution_parser import product_rank

logger = structlog.get_logger(__name__)


async def owned_accounts(session: AsyncSession, user: User) -> list[Account]:
    """Every Account this user owns, closed ones included, in the order the
    owner put them in. Those with no place yet follow: the main Accounts
    before the savings, each by name regardless of case, then oldest first,
    as names may repeat."""
    result = await session.execute(
        select(Account)
        .where(Account.user_id == user.id)
        .order_by(func.lower(Account.name), Account.created_at)
    )
    # Sorted here and not in the query: which Product is the main one is for
    # its bank to say. The sort is stable, so names stay in order within one.
    accounts = sorted(
        result.scalars().all(),
        key=lambda account: (
            (0, account.position)
            if account.position is not None
            else (1, product_rank(account.institution, account.product))
        ),
    )
    logger.debug("accounts.listed", count=len(accounts))
    return accounts


async def lock_user(session: AsyncSession, user: User) -> None:
    """Lock the user's own row until the caller commits, against another
    writer of something that belongs to the user as a whole, such as the
    order of a list."""
    await session.execute(
        # FOR NO KEY UPDATE: a row that merely refers to the user, such as
        # a new Category, need not wait.
        select(User.id)
        .where(User.id == user.id)
        .with_for_update(key_share=True)
    )


async def lock_accounts(session: AsyncSession, user: User) -> None:
    """Lock all of this user's Accounts until the caller commits.

    Taken, before anything else, by every write that adds an Account or
    changes which Aliases exist: it decides about every transfer the user
    has, so no upload, filing or other such write may run beside it.

    The user's own row comes first, because an Account that is being created
    has no row to lock yet: without it an upload into the new Account could
    slip past a change of Aliases that never saw it. The Accounts follow in
    the order of their ids. Everything that locks more than one of these
    rows keeps that order, and takes a Reimbursement only after them.
    """
    await lock_user(session, user)
    await session.execute(
        select(Account.id)
        .where(Account.user_id == user.id)
        .order_by(Account.id)
        .with_for_update()
    )


async def lock_accounts_of(
    session: AsyncSession, user: User, transaction_ids: Sequence[UUID]
) -> None:
    """Lock the Accounts these Transactions are on until the caller commits.

    Taken before filing a Transaction or grouping a transfer, and the
    Transactions are read after it. An Alias write holds every Account, so
    neither can act on a type the other is changing.
    """
    await session.execute(
        select(Account.id)
        .where(
            Account.user_id == user.id,
            Account.id.in_(
                select(Transaction.account_id).where(
                    Transaction.id.in_(transaction_ids)
                )
            ),
        )
        .order_by(Account.id)
        .with_for_update()
    )


async def owned_account(
    session: AsyncSession,
    user: User,
    account_id: UUID,
    *,
    for_update: bool = False,
) -> Account:
    """One of this user's Accounts. Raises AccountNotFoundError.

    `for_update` locks the row until the caller commits. Closing, deleting,
    uploading, confirming and discarding each check a state another of them
    changes, so each takes it before checking: two of them at once cannot
    both pass. The last two know only a batch: `owned_batch` locks for them.
    """
    query = select(Account).where(
        Account.user_id == user.id, Account.id == account_id
    )
    if for_update:
        query = query.with_for_update()
    # The locked row is the current one: an Account this session read before
    # waiting for the lock takes its values.
    result = await session.execute(
        query, execution_options={"populate_existing": for_update}
    )
    account = result.scalar_one_or_none()
    logger.debug(
        "account.get", account_id=str(account_id), found=account is not None
    )
    if account is None:
        raise AccountNotFoundError(account_id=str(account_id))
    return account


async def owned_batch(
    session: AsyncSession,
    user: User,
    batch_id: UUID,
    *,
    for_update: bool = False,
) -> UploadBatch:
    """One Upload Batch on this user's Accounts. Raises BatchNotFoundError.

    `for_update` locks its Account, the row every change to a Draft waits
    on, until the caller commits. The batch is read by a second query, once
    the lock is held: read together, it would still be what it was before
    the wait, a Draft that has been confirmed or discarded since.
    """
    query = (
        select(UploadBatch)
        .join(Account, UploadBatch.account_id == Account.id)
        .where(Account.user_id == user.id, UploadBatch.id == batch_id)
    )
    if for_update:
        await session.execute(
            query.with_only_columns(Account.id).with_for_update(of=Account)
        )
    result = await session.execute(query)
    batch = result.scalar_one_or_none()
    logger.debug("batch.get", batch_id=str(batch_id), found=batch is not None)
    if batch is None:
        raise BatchNotFoundError(batch_id=str(batch_id))
    return batch


def owned_transactions(user: User) -> Select[tuple[Transaction]]:
    """A query over every Transaction on this user's Accounts.

    Returned unexecuted, for the caller to narrow - to one Account, to its
    confirmed history - without restating the join that scopes it.
    """
    return (
        select(Transaction)
        .join(Account, Transaction.account_id == Account.id)
        .where(Account.user_id == user.id)
    )


async def owned_transaction(
    session: AsyncSession,
    user: User,
    transaction_id: UUID,
    *,
    for_update: bool = False,
) -> Transaction:
    """One Transaction on this user's Accounts. Raises
    TransactionNotFoundError.

    `for_update` locks its Account first, as `owned_batch` does.
    """
    if for_update:
        await lock_accounts_of(session, user, [transaction_id])
    result = await session.execute(
        owned_transactions(user).where(Transaction.id == transaction_id)
    )
    transaction = result.scalar_one_or_none()
    logger.debug(
        "transaction.get",
        transaction_id=str(transaction_id),
        found=transaction is not None,
    )
    if transaction is None:
        raise TransactionNotFoundError(transaction_id=str(transaction_id))
    return transaction


def owned_categories(user: User) -> Select[tuple[Category]]:
    """A query over every Category this user owns, archived ones included.

    Returned unexecuted, for the caller to narrow - to the active ones, to
    one name - without restating the predicate that scopes it.
    """
    return select(Category).where(Category.user_id == user.id)


async def owned_category(
    session: AsyncSession, user: User, category_id: UUID
) -> Category:
    """One of this user's Categories, archived or not. Raises
    CategoryNotFoundError.

    The `user_id` predicate matters more here than anywhere: a foreign key
    only asserts that a category exists *somewhere*, so without it a caller
    could attach another user's category to their own transaction.
    """
    result = await session.execute(
        owned_categories(user).where(Category.id == category_id)
    )
    category = result.scalar_one_or_none()
    logger.debug(
        "category.get",
        category_id=str(category_id),
        found=category is not None,
    )
    if category is None:
        raise CategoryNotFoundError(category_id=str(category_id))
    return category


def owned_category_groups(user: User) -> Select[tuple[CategoryGroup]]:
    """A query over every Category Group this user owns, unexecuted."""
    return select(CategoryGroup).where(CategoryGroup.user_id == user.id)


async def owned_category_group(
    session: AsyncSession,
    user: User,
    group_id: UUID,
    *,
    for_key_share: bool = False,
) -> CategoryGroup:
    """One of this user's Category Groups. Raises CategoryGroupNotFoundError.

    `for_key_share` locks the row until the caller commits, against its
    deletion alone: that is the foreign key's own lock, weaker than
    `for_update`. For a write that renames the group or refers to it: found
    and then gone, it would break that write instead of reading as missing.
    """
    query = owned_category_groups(user).where(CategoryGroup.id == group_id)
    if for_key_share:
        query = query.with_for_update(read=True, key_share=True)
    result = await session.execute(query)
    group = result.scalar_one_or_none()
    logger.debug(
        "category_group.get", group_id=str(group_id), found=group is not None
    )
    if group is None:
        raise CategoryGroupNotFoundError(group_id=str(group_id))
    return group


def owned_reimbursements(user: User) -> Select[tuple[Reimbursement]]:
    """A query over every Reimbursement this user owns, unexecuted."""
    return select(Reimbursement).where(Reimbursement.user_id == user.id)


async def owned_reimbursement(
    session: AsyncSession,
    user: User,
    reimbursement_id: UUID,
    *,
    for_update: bool = False,
) -> Reimbursement:
    """One of this user's Reimbursements. Raises ReimbursementNotFoundError.

    `for_update` locks the row until the caller commits. Every write that
    can move the group's totals takes it, so two concurrent writes cannot
    both pass the settlement check on the same old totals.
    """
    query = owned_reimbursements(user).where(
        Reimbursement.id == reimbursement_id
    )
    if for_update:
        query = query.with_for_update()
    result = await session.execute(query)
    reimbursement = result.scalar_one_or_none()
    logger.debug(
        "reimbursement.get",
        reimbursement_id=str(reimbursement_id),
        found=reimbursement is not None,
    )
    if reimbursement is None:
        raise ReimbursementNotFoundError(reimbursement_id=str(reimbursement_id))
    return reimbursement


def owned_purchases(user: User) -> Select[tuple[ReimbursedPurchase]]:
    """A query over the purchases of every Reimbursement this user owns,
    unexecuted, for the caller to narrow."""
    return (
        select(ReimbursedPurchase)
        .join(
            Reimbursement,
            ReimbursedPurchase.reimbursement_id == Reimbursement.id,
        )
        .where(Reimbursement.user_id == user.id)
    )


async def owned_purchase(
    session: AsyncSession,
    user: User,
    reimbursement_id: UUID,
    purchase_id: UUID,
) -> ReimbursedPurchase:
    """One purchase of one of this user's Reimbursements. Raises
    ReimbursedPurchaseNotFoundError, also for a purchase of the user's own
    other Reimbursement: the path names both."""
    result = await session.execute(
        owned_purchases(user).where(
            Reimbursement.id == reimbursement_id,
            ReimbursedPurchase.id == purchase_id,
        )
    )
    purchase = result.scalar_one_or_none()
    logger.debug(
        "reimbursed_purchase.get",
        purchase_id=str(purchase_id),
        found=purchase is not None,
    )
    if purchase is None:
        raise ReimbursedPurchaseNotFoundError(purchase_id=str(purchase_id))
    return purchase
