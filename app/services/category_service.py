"""The owner's flat list of Categories: create, list, rename, archive.

A Category is never deleted (GLOSSARY: Category). Archiving clears
`is_active` and nothing else: it hides the Category from what is offered for
picking, and every Transaction already filed under it keeps it.
"""

import time
from uuid import UUID

import structlog
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import elapsed_ms
from app.core.exceptions import (
    CategoryNameAlreadyTakenError,
    CategoryNameTakenByArchivedError,
)
from app.models import Category, User
from app.schemas import CategoryCreate, CategoryUpdate
from app.services.ownership import owned_categories, owned_category

logger = structlog.get_logger(__name__)


async def _name_taken(
    session: AsyncSession, user: User, name: str
) -> CategoryNameAlreadyTakenError:
    """The refusal for a name the database has just said is taken.

    The holder is looked up only after the unique constraint has decided, so
    the answer cannot race a concurrent create the way a pre-check would.
    Called after the caller's rollback, which expired every loaded object,
    the user included: reading `user.id` lazily would fail under asyncio.
    """
    await session.refresh(user)
    result = await session.execute(
        owned_categories(user).where(Category.name == name)
    )
    holder = result.scalar_one_or_none()
    if holder is not None and not holder.is_active:
        return CategoryNameTakenByArchivedError(
            name=name, archived_category_id=str(holder.id)
        )
    # Active, or renamed away between the refusal and this read: either way
    # the name was taken when the write was tried.
    return CategoryNameAlreadyTakenError(name=name)


async def list_categories(
    session: AsyncSession, user: User, *, include_archived: bool = False
) -> list[Category]:
    """This user's Categories by name; the archived ones only when asked."""
    query = owned_categories(user).order_by(Category.name)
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
    the unique constraint on (user_id, name) decides, and its IntegrityError
    is translated here instead of reaching the client as a 500.
    """
    started = time.perf_counter()
    # user_id comes from contextvars (bound by get_current_user).
    logger.info(
        "category.create.started",
        name=data.name,
        has_description=data.description is not None,
    )

    category = Category(
        user_id=user.id, name=data.name, description=data.description
    )
    session.add(category)
    try:
        await session.commit()
    except IntegrityError as ex:
        await session.rollback()
        # The only constraint reachable here is (user_id, name): the user_id
        # FK is satisfied by the authenticated caller.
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

    for key, value in changes.items():
        setattr(category, key, value)

    try:
        await session.commit()
    except IntegrityError as ex:
        await session.rollback()
        # The only constraint an update can break is (user_id, name), and
        # only a new name reaches it.
        raise await _name_taken(session, user, changes["name"]) from ex

    await session.refresh(category)
    logger.info(
        "category.updated",
        fields=changed_fields,
        is_active=category.is_active,
        duration_ms=elapsed_ms(started),
    )
    return category
