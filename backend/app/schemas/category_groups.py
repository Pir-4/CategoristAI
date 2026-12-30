from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.text import Storable

# Bounded by the column, String(30), and stripped like a Category's name.
# Compared ignoring case in the database
# (uq_category_groups_user_id_lower_name).
CategoryGroupName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=30),
    Storable,
    Field(title="Category group name"),
]


class CategoryGroupCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CategoryGroupName


class CategoryGroupUpdate(BaseModel):
    """A new name. Required, unlike in the other updates: it is the only
    thing a group has to change."""

    model_config = ConfigDict(extra="forbid")

    name: CategoryGroupName


class CategoryGroupResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
