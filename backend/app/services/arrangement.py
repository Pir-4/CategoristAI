"""The order the owner puts their Accounts, Category Groups and Categories in.

A row's `position` is its place in its list, or None until the owner first
moves something there. The list is then numbered whole, from the order it was
shown in, so moving one row leaves every other where the owner saw it. A row
that comes later has no place yet and is listed after those that have one.
"""

from collections.abc import Sequence
from typing import Protocol
from uuid import UUID

from app.core.exceptions import PlaceNotFoundError


class Arranged(Protocol):
    id: UUID
    position: int | None


def place[Row: Arranged](
    rows: Sequence[Row], moved: Row, before_id: UUID | None
) -> None:
    """Number `rows`, given in the order they are listed, with `moved` right
    before the row `before_id`, or last when that is None.

    `moved` may be new to the list, as a Category is that comes from another
    group. Raises PlaceNotFoundError when `before_id` is not in the list: it
    was deleted or moved away since the client read it, and any place chosen
    instead would be a guess.
    """
    others = [row for row in rows if row.id != moved.id]
    index = len(others)
    if before_id is not None:
        ids = [row.id for row in others]
        if before_id not in ids:
            raise PlaceNotFoundError(before_id=str(before_id))
        index = ids.index(before_id)
    for position, row in enumerate([*others[:index], moved, *others[index:]]):
        row.position = position
