from uuid import UUID

import structlog
from fastapi import Depends, Response, status
from fastapi.routing import APIRouter

from app.api.dependencies import get_current_user
from app.core import AsyncSession, get_session
from app.models import User
from app.schemas import (
    CategoryGroupCreate,
    CategoryGroupResponse,
    CategoryGroupUpdate,
    Place,
)
from app.services import category_group_service

router = APIRouter(prefix="/category-groups", tags=["category groups"])


@router.get("")
async def get_category_groups(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[CategoryGroupResponse]:
    """Your groups in your order, those with no place yet last, by name.
    Which one a category is in, the category says."""
    groups = await category_group_service.list_groups(session, user)
    return [CategoryGroupResponse.model_validate(group) for group in groups]


@router.post("")
async def create_category_group(
    data: CategoryGroupCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CategoryGroupResponse:
    group = await category_group_service.create_group(session, user, data)
    return CategoryGroupResponse.model_validate(group)


@router.patch("/{group_id}")
async def rename_category_group(
    group_id: UUID,
    data: CategoryGroupUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CategoryGroupResponse:
    structlog.contextvars.bind_contextvars(group_id=str(group_id))
    group = await category_group_service.rename_group(
        session, user, group_id, data
    )
    return CategoryGroupResponse.model_validate(group)


@router.delete("/{group_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category_group(
    group_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Delete a group. Its categories stay, without a group, and so does
    everything filed under them."""
    structlog.contextvars.bind_contextvars(group_id=str(group_id))
    await category_group_service.delete_group(session, user, group_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/{group_id}/place", status_code=status.HTTP_204_NO_CONTENT)
async def place_category_group(
    group_id: UUID,
    data: Place,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Put a group in its place among the others."""
    structlog.contextvars.bind_contextvars(group_id=str(group_id))
    await category_group_service.place_group(session, user, group_id, data)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
