from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.partial_update import PartialUpdate
from app.schemas.text import Storable

# Bounded by the column, String(30). Surrounding whitespace is stripped
# before the bounds are checked, so "Groceries " is stored as "Groceries" and
# a name of spaces alone is refused; the casing is kept as written. Names are
# compared ignoring case in the database (uq_categories_user_id_lower_name).
CategoryName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=30),
    Storable,
    Field(title="Category name"),
]
CategoryDescription = Annotated[
    str,
    Storable,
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
    model_config = ConfigDict(extra="forbid")

    name: CategoryName
    description: CategoryDescription | None = None
    group_id: UUID | None = None


class CategoryUpdate(PartialUpdate):
    """A partial update. A field left out stays as it is.

    `null` means different things per field, by what the column can hold:
    `description` and `group_id` are optional, so an explicit `null` clears
    them; `name` and `is_active` always hold a value, so `null` there changes
    nothing, as on the other update endpoints. `is_active: false` archives
    the Category, `true` brings it back.
    """

    model_config = ConfigDict(extra="forbid")

    name: CategoryName | None = None
    description: CategoryDescription | None = None
    group_id: UUID | None = Field(
        default=None,
        description=(
            "The group to put the Category into; null takes it out of the "
            "one it is in."
        ),
    )
    is_active: bool | None = Field(
        default=None,
        description=(
            "false archives the Category: it is no longer offered for "
            "picking, and everything already filed under it stays there. "
            "true unarchives it."
        ),
    )

    clearable = frozenset({"description", "group_id"})


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    group_id: UUID | None
    is_active: bool
    created_at: datetime
