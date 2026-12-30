from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Place(BaseModel):
    """Where to put a row of a list. Named by its neighbour and not by a
    number, so that it means the same after a change made elsewhere."""

    model_config = ConfigDict(extra="forbid")

    before_id: UUID | None = Field(
        description="The row to put it right before; null puts it last."
    )


class CategoryPlace(Place):
    group_id: UUID | None = Field(
        description=(
            "The group to put the Category into, null for none. `before_id` "
            "is one of that group's."
        )
    )
