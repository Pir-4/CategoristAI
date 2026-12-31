"""The owner's Categories: create, list, rename, put into a group and
in order, archive.

A Category is never deleted (GLOSSARY: Category). Archiving clears
`is_active` and nothing else: it hides the Category from what is offered for
picking, and every Transaction already filed under it keeps it.
"""

import time
from uuid import UUID

import structlog
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import elapsed_ms
from app.core.exceptions import (
    CategoryArchivedError,
    CategoryGroupNotFoundError,
    CategoryGroupReferenceNotFoundError,
    CategoryNameAlreadyTakenError,
    CategoryNameTakenByArchivedError,
    CategoryNotFoundError,
    TransactionCategoryNotFoundError,
)
from app.models import Category, User
from app.schemas import CategoryCreate, CategoryPlace, CategoryUpdate
from app.services.arrangement import place
from app.services.ownership import (
    lock_user,
    owned_categories,
    owned_category,
    owned_category_group,
)

logger = structlog.get_logger(__name__)

LISTED = (Category.position.nulls_last(), Category.name)


async def _name_taken(
    session: AsyncSession, user: User, name: str
) -> CategoryNameAlreadyTakenError:
    """The refusal for a name the database has just said is taken.

    The holder is looked up only after the unique index has decided, so
    the answer cannot race a concurrent create the way a pre-check would.
    It is matched as the index matches, ignoring case: "groceries" is held
    by "Groceries".
    Called after the caller's rollback, which expired every loaded object,
    the user included: reading `user.id` lazily would fail under asyncio.
    """
    await session.refresh(user)
    result = await session.execute(
        owned_categories(user).where(
            func.lower(Category.name) == func.lower(name)
        )
    )
    holder = result.scalar_one_or_none()
    if holder is not None and not holder.is_active:
        return CategoryNameTakenByArchivedError(
            name=name, archived_category_id=str(holder.id)
        )
    # Active, or renamed away between the refusal and this read: either way
    # the name was taken when the write was tried.
    return CategoryNameAlreadyTakenError(name=name)


async def _check_group(
    session: AsyncSession, user: User, group_id: UUID
) -> None:
    """Refuse a group the caller does not have, named in the body of a
    Category. It stays until the caller commits."""
    try:
        await owned_category_group(session, user, group_id, for_key_share=True)
    except CategoryGroupNotFoundError as ex:
        raise CategoryGroupReferenceNotFoundError(
            group_id=str(group_id)
        ) from ex


async def usable_category(
    session: AsyncSession, user: User, category_id: UUID
) -> Category:
    """The Category a request names to file something new under: the
    caller's own and not archived. The one meaning of "a Category I can use"
    (spec, story 77), for a Transaction and a Reimbursed Purchase alike.

    Ownership comes before the archive flag, so somebody else's archived
    Category reads as missing, never as archived. Not a 404: the path named
    a resource that exists; what is wrong is a reference in the body. The
    error keeps its `transaction_category_not_found` code for purchases too:
    an ErrorCode is part of the API contract, and the message names no
    Transaction.
    """
    try:
        category = await owned_category(session, user, category_id)
    except CategoryNotFoundError as ex:
        raise TransactionCategoryNotFoundError(
            category_id=str(category_id)
        ) from ex
    if not category.is_active:
        raise CategoryArchivedError(category_id=str(category_id))
    return category


async def list_categories(
    session: AsyncSession, user: User, *, include_archived: bool = False
) -> list[Category]:
    """This user's Categories; the archived ones only when asked. Those of
    one group are in the owner's order, and those with no place yet follow by
    name. Between groups the order means nothing."""
    query = owned_categories(user).order_by(*LISTED)
    if not include_archived:
        query = query.where(Category.is_active)
    result = await session.execute(query)
    categories = list(result.scalars().all())
    logger.debug(
        "categories.listed",
        count=len(categories),
        include_archived=include_archived,
    )
    return categories


async def create_category(
    session: AsyncSession, user: User, data: CategoryCreate
) -> Category:
    """Create a Category. Name uniqueness is decided by the database.

    A pre-check would not hold - two concurrent requests both pass it - so
    the unique index on (user_id, lower(name)) decides, and its IntegrityError
    is translated here instead of reaching the client as a 500.
    """
    started = time.perf_counter()
    # user_id comes from contextvars (bound by get_current_user).
    logger.info(
        "category.create.started",
        name=data.name,
        has_description=data.description is not None,
        has_group=data.group_id is not None,
        kind=str(data.kind),
    )

    if data.group_id is not None:
        await _check_group(session, user, data.group_id)

    category = Category(
        user_id=user.id,
        name=data.name,
        description=data.description,
        group_id=data.group_id,
        kind=data.kind,
    )
    session.add(category)
    try:
        await session.commit()
    except IntegrityError as ex:
        await session.rollback()
        # The only constraint reachable here is the name index: the user_id
        # FK is satisfied by the authenticated caller, the group_id FK by
        # `_check_group`.
        raise await _name_taken(session, user, data.name) from ex

    await session.refresh(category)
    logger.info(
        "category.created",
        category_id=str(category.id),
        name=category.name,
        duration_ms=elapsed_ms(started),
    )
    return category


async def update_category(
    session: AsyncSession, user: User, category_id: UUID, data: CategoryUpdate
) -> Category:
    """Apply a partial update. Raises CategoryNotFoundError for a Category
    that is not this user's."""
    started = time.perf_counter()
    changes = data.changes()
    changed_fields = sorted(changes)
    logger.info("category.update.started", fields=changed_fields)

    category = await owned_category(session, user, category_id)

    if not changes:
        # Nothing to apply: skip the commit and do not log an update that
        # did not happen. The lookup above still ran, so an unknown id is a
        # 404 however empty the body is.
        logger.info(
            "category.update.skipped",
            reason="empty_payload",
            duration_ms=elapsed_ms(started),
        )
        return category

    if changes.get("group_id") is not None:
        await _check_group(session, user, changes["group_id"])

    if "group_id" in changes and changes["group_id"] != category.group_id:
        # Its place was among the Categories it leaves; here it comes last.
        category.position = None
    for key, value in changes.items():
        setattr(category, key, value)

    try:
        await session.commit()
    except IntegrityError as ex:
        await session.rollback()
        # The only constraint an update can break is the name index, and
        # only a new name reaches it: the group is held by `_check_group`.
        raise await _name_taken(session, user, changes["name"]) from ex

    await session.refresh(category)
    logger.info(
        "category.updated",
        fields=changed_fields,
        is_active=category.is_active,
        duration_ms=elapsed_ms(started),
    )
    return category


async def place_category(
    session: AsyncSession, user: User, category_id: UUID, data: CategoryPlace
) -> None:
    """Put a Category where the owner wants it in a group, its own or
    another, or among those in none."""
    started = time.perf_counter()
    logger.info("category.place.started", has_group=data.group_id is not None)
    await lock_user(session, user)
    category = await owned_category(session, user, category_id)
    if data.group_id is not None:
        await _check_group(session, user, data.group_id)
    # Archived ones too: brought back, one is where it was.
    result = await session.execute(
        owned_categories(user)
        .where(Category.group_id == data.group_id)
        .order_by(*LISTED)
    )
    place(result.scalars().all(), category, data.before_id)
    category.group_id = data.group_id
    await session.commit()
    logger.info("category.placed", duration_ms=elapsed_ms(started))
