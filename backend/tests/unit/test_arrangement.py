"""Where a moved row lands in the owner's order (`services/arrangement.py`).

Pure: real rows that are never saved. That the order is stored and listed is
`tests/integration/test_arrangement_flow.py`.
"""

from dataclasses import dataclass
from uuid import UUID, uuid4

import pytest

from app.core.exceptions import PlaceNotFoundError
from app.models import CategoryGroup
from app.services.arrangement import place

IDS: dict[str, UUID] = {name: uuid4() for name in "ABCX"}


@dataclass(frozen=True)
class Case:
    id: str
    moved: str
    before: str | None
    expected: str


CASES = [
    Case("up", moved="C", before="A", expected="CAB"),
    Case("down", moved="A", before="C", expected="BAC"),
    Case("last", moved="A", before=None, expected="BCA"),
    # Where it is already: a list is numbered, and nothing moves.
    Case("in_place", moved="B", before="C", expected="ABC"),
    # From another group, so not in this list yet.
    Case("new_to_the_list", moved="X", before="B", expected="AXBC"),
]


def rows() -> dict[str, CategoryGroup]:
    # None has a place yet: they stand as they are listed.
    return {
        name: CategoryGroup(id=IDS[name], name=name, position=None)
        for name in IDS
    }


@pytest.mark.parametrize("case", CASES, ids=[c.id for c in CASES])
def test_a_moved_row_lands_before_the_one_named(case: Case):
    """The others keep the order they were shown in, placed or not."""
    by_name = rows()
    listed = [by_name[name] for name in "ABC"]

    place(
        listed, by_name[case.moved], IDS[case.before] if case.before else None
    )

    placed = {
        row.position: row.name
        for row in by_name.values()
        if row.position is not None
    }
    assert placed == dict(enumerate(case.expected))


@pytest.mark.parametrize("before", ["X", "B"], ids=["not_listed", "itself"])
def test_a_place_that_is_not_in_the_list_is_refused(before: str):
    """No place is guessed for it, and nothing is numbered."""
    by_name = rows()

    with pytest.raises(PlaceNotFoundError):
        place([by_name[name] for name in "ABC"], by_name["B"], IDS[before])

    assert {row.position for row in by_name.values()} == {None}
