"""The headings the owner arranges their Categories under: create, list,
rename, delete.

Which group a Category is in is the Category's own field, written by
`category_service`. Deleting a group empties that field and nothing else.
"""

import time
from uuid import UUID

import structlog
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import elapsed_ms
from app.core.exceptions import CategoryGroupNameAlreadyTakenError
from app.models import CategoryGroup, User
from app.schemas import CategoryGroupCreate, CategoryGroupUpdate
from app.services.ownership import owned_category_group, owned_category_groups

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
    """This user's groups by name, those without a Category included."""
    result = await session.execute(
        owned_category_groups(user).order_by(CategoryGroup.name)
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


async def delete_group(
    session: AsyncSession, user: User, group_id: UUID
) -> None:
    """Delete a heading. Its Categories stay, without a group: the database
    empties their reference (`Category.group_id`)."""
    started = time.perf_counter()
    logger.info("category_group.delete.started")
    group = await owned_category_group(session, user, group_id)
    await session.delete(group)
    await session.commit()
    logger.info("category_group.deleted", duration_ms=elapsed_ms(started))
