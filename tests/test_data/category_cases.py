"""Category name cases - when a name is taken (spec: user stories 13-15).
Read by `tests/integration/test_categories_flow.py`.

`NameCase` is one claim on the name of an existing Category, the holder,
archived when `holder_archived`. `operation` is how the name is claimed: a
new Category created with it, another Category renamed to it, or the holder
renamed to it. `spelling` is how the claim writes the holder's name, by
`spelled()`. The expectation is the status and, for a refusal, its
`ErrorCode`; an accepted claim stores the name as the claim wrote it, minus
the surrounding whitespace.

Expected values come from the owner's decision of 2026-12-19 - a name is one
name whatever its case and surrounding whitespace - never from the code.
"""

from dataclasses import dataclass
from typing import Literal

from app.core import ErrorCode

NameOperation = Literal["create", "rename", "rename_itself"]
Spelling = Literal["exact", "other_case", "padded"]


def spelled(name: str, spelling: Spelling) -> str:
    """The holder's name as a claim writes it."""
    match spelling:
        case "exact":
            return name
        case "other_case":
            return name.upper()
        case "padded":
            return f"  {name} "


@dataclass(frozen=True, kw_only=True)
class NameCase:
    id: str
    operation: NameOperation
    holder_archived: bool = False
    spelling: Spelling = "exact"
    status: int
    code: ErrorCode | None = None


# A name is unique per user across active and archived Categories, on both
# write paths. When the holder is archived the refusal has its own code and
# names it, so the client can offer to unarchive it instead of a twin.
_TAKEN: list[NameCase] = [
    NameCase(
        id="a_taken_name_is_refused_on_create",
        operation="create",
        status=409,
        code=ErrorCode.CATEGORY_NAME_ALREADY_TAKEN,
    ),
    NameCase(
        id="a_taken_name_is_refused_on_rename",
        operation="rename",
        status=409,
        code=ErrorCode.CATEGORY_NAME_ALREADY_TAKEN,
    ),
    NameCase(
        id="an_archived_holder_is_named_on_create",
        operation="create",
        holder_archived=True,
        status=409,
        code=ErrorCode.CATEGORY_NAME_TAKEN_BY_ARCHIVED,
    ),
    NameCase(
        id="an_archived_holder_is_named_on_rename",
        operation="rename",
        holder_archived=True,
        status=409,
        code=ErrorCode.CATEGORY_NAME_TAKEN_BY_ARCHIVED,
    ),
]

# "Groceries" and "groceries " are the same Category: case is ignored and
# surrounding whitespace stripped, so neither spelling makes a twin. Renaming
# a Category to another casing of its own name is not a clash with itself.
_SPELLING: list[NameCase] = [
    NameCase(
        id="another_casing_is_refused_on_create",
        operation="create",
        spelling="other_case",
        status=409,
        code=ErrorCode.CATEGORY_NAME_ALREADY_TAKEN,
    ),
    NameCase(
        # The holder is found by its name whatever the case, or the refusal
        # could not say it is archived.
        id="another_casing_of_an_archived_name_names_the_holder_on_rename",
        operation="rename",
        holder_archived=True,
        spelling="other_case",
        status=409,
        code=ErrorCode.CATEGORY_NAME_TAKEN_BY_ARCHIVED,
    ),
    NameCase(
        id="surrounding_whitespace_is_refused_on_create",
        operation="create",
        spelling="padded",
        status=409,
        code=ErrorCode.CATEGORY_NAME_ALREADY_TAKEN,
    ),
    NameCase(
        id="surrounding_whitespace_is_refused_on_rename",
        operation="rename",
        spelling="padded",
        status=409,
        code=ErrorCode.CATEGORY_NAME_ALREADY_TAKEN,
    ),
    NameCase(
        id="renaming_to_another_casing_of_its_own_name_is_allowed",
        operation="rename_itself",
        spelling="other_case",
        status=200,
    ),
]

NAME_CASES: list[NameCase] = [*_TAKEN, *_SPELLING]
