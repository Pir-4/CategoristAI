from typing import Any, ClassVar

from pydantic import BaseModel


class PartialUpdate(BaseModel):
    """A PATCH body: a field left out stays as it is.

    `null` means different things per field, by what the column can hold:
    on a field named in `clearable` an explicit `null` clears it; any other
    field always holds a value, so `null` there changes nothing. "Not sent"
    and "sent as null" are told apart by what was sent, not by
    `exclude_none`, which cannot see the difference.
    """

    clearable: ClassVar[frozenset[str]]
    """The fields whose column may hold a null. No default: each update
    schema names its own, so a nullable field is a decision, never a
    fallback."""

    def changes(self) -> dict[str, Any]:
        """The fields to write: those sent, minus a `null` on a field that
        cannot hold one."""
        sent = self.model_dump(exclude_unset=True)
        return {
            key: value
            for key, value in sent.items()
            if value is not None or key in self.clearable
        }
