from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.partial_update import PartialUpdate

# Bounded by the column, String(30).
CategoryName = Annotated[
    str, Field(min_length=1, max_length=30, title="Category name")
]
CategoryDescription = Annotated[
    str,
    Field(
        min_length=5,
        title="Category description",
        description=(
            "What belongs in this Category, for telling two close ones "
            "apart ('Household' and 'Groceries')."
        ),
    ),
]


class CategoryCreate(BaseModel):
    name: CategoryName
    description: CategoryDescription | None = None


class CategoryUpdate(PartialUpdate):
    """A partial update. A field left out stays as it is.

    `null` means different things per field, by what the column can hold:
    `description` is optional, so an explicit `null` clears it; `name` and
    `is_active` always hold a value, so `null` there changes nothing, as on
    the other update endpoints. `is_active: false` archives the Category,
    `true` brings it back.
    """

    name: CategoryName | None = None
    description: CategoryDescription | None = None
    is_active: bool | None = Field(
        default=None,
        description=(
            "false archives the Category: it is no longer offered for "
            "picking, and everything already filed under it stays there. "
            "true unarchives it."
        ),
    )

    clearable = frozenset({"description"})


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    is_active: bool
    created_at: datetime
