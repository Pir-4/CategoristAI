from uuid import UUID

import structlog
from fastapi import Depends, Query
from fastapi.routing import APIRouter

from app.api.dependencies import get_current_user
from app.core import AsyncSession, get_session
from app.models import User
from app.schemas import CategoryCreate, CategoryResponse, CategoryUpdate
from app.services import category_service, ownership

# No DELETE, on purpose: a Category is archived, never deleted, so months of
# filing cannot vanish by a misclick (PATCH with is_active=false).
router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("")
async def get_categories(
    include_archived: bool = Query(
        default=False,
        description=(
            "Also return archived Categories, for finding one to bring back. "
            "Left out, the list is what is offered for picking."
        ),
    ),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[CategoryResponse]:
    categories = await category_service.list_categories(
        session, user, include_archived=include_archived
    )
    return [CategoryResponse.model_validate(c) for c in categories]


@router.get("/{category_id}")
async def get_category(
    category_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CategoryResponse:
    """One Category, archived or not. Another user's is a 404."""
    structlog.contextvars.bind_contextvars(category_id=str(category_id))
    category = await ownership.owned_category(session, user, category_id)
    return CategoryResponse.model_validate(category)


@router.post("")
async def create_category(
    data: CategoryCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CategoryResponse:
    category = await category_service.create_category(session, user, data)
    return CategoryResponse.model_validate(category)


@router.patch("/{category_id}")
async def update_category(
    category_id: UUID,
    data: CategoryUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CategoryResponse:
    structlog.contextvars.bind_contextvars(category_id=str(category_id))
    category = await category_service.update_category(
        session, user, category_id, data
    )
    return CategoryResponse.model_validate(category)
