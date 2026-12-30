"""The headings the owner arranges their Categories under: create, list,
rename, put in order, delete.

Which group a Category is in is the Category's own field, written by
`category_service`. Deleting a group empties that field and nothing else.
"""

import time
from uuid import UUID

import structlog
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import elapsed_ms
from app.core.exceptions import CategoryGroupNameAlreadyTakenError
from app.models import Category, CategoryGroup, User
from app.schemas import CategoryGroupCreate, CategoryGroupUpdate, Place
from app.services.arrangement import place
from app.services.ownership import (
    lock_user,
    owned_category_group,
    owned_category_groups,
)

logger = structlog.get_logger(__name__)


async def _commit_name(session: AsyncSession, name: str) -> None:
    """Commit a new or changed name. Whether it is free is decided by the
    unique index: two requests at once would both pass a check made before."""
    try:
        await session.commit()
    except IntegrityError as ex:
        await session.rollback()
        # The only constraint reachable: the user_id FK is satisfied by the
        # authenticated caller.
        raise CategoryGroupNameAlreadyTakenError(name=name) from ex


async def list_groups(session: AsyncSession, user: User) -> list[CategoryGroup]:
    """This user's groups in the owner's order, those with no place yet
    after them by name. Those without a Category are included."""
    result = await session.execute(
        owned_category_groups(user).order_by(
            CategoryGroup.position.nulls_last(), CategoryGroup.name
        )
    )
    groups = list(result.scalars().all())
    logger.debug("category_groups.listed", count=len(groups))
    return groups


async def create_group(
    session: AsyncSession, user: User, data: CategoryGroupCreate
) -> CategoryGroup:
    started = time.perf_counter()
    logger.info("category_group.create.started", name=data.name)
    group = CategoryGroup(user_id=user.id, name=data.name)
    session.add(group)
    await _commit_name(session, data.name)
    logger.info(
        "category_group.created",
        group_id=str(group.id),
        name=group.name,
        duration_ms=elapsed_ms(started),
    )
    return group


async def rename_group(
    session: AsyncSession,
    user: User,
    group_id: UUID,
    data: CategoryGroupUpdate,
) -> CategoryGroup:
    started = time.perf_counter()
    logger.info("category_group.rename.started")
    group = await owned_category_group(
        session, user, group_id, for_key_share=True
    )
    group.name = data.name
    await _commit_name(session, data.name)
    logger.info(
        "category_group.renamed",
        name=group.name,
        duration_ms=elapsed_ms(started),
    )
    return group


async def place_group(
    session: AsyncSession, user: User, group_id: UUID, data: Place
) -> None:
    """Put a group where the owner wants it among the others."""
    started = time.perf_counter()
    logger.info("category_group.place.started")
    await lock_user(session, user)
    group = await owned_category_group(session, user, group_id)
    place(await list_groups(session, user), group, data.before_id)
    await session.commit()
    logger.info("category_group.placed", duration_ms=elapsed_ms(started))


async def delete_group(
    session: AsyncSession, user: User, group_id: UUID
) -> None:
    """Delete a heading. Its Categories stay, without a group: the database
    empties their reference (`Category.group_id`). Their places go with it:
    among the Categories in no group they would mean nothing."""
    started = time.perf_counter()
    logger.info("category_group.delete.started")
    group = await owned_category_group(session, user, group_id)
    await session.execute(
        update(Category)
        .where(Category.group_id == group.id)
        .values(position=None)
    )
    await session.delete(group)
    await session.commit()
    logger.info("category_group.deleted", duration_ms=elapsed_ms(started))
