"""Column type for the project's StrEnum values.

Why this exists. `Mapped[BankState] = mapped_column(String(20))` *looks* like
it stores an enum, and it reads perfectly, but SQLAlchemy only writes the
value - on the way back the attribute holds a plain `str`. Everything built
on `==` keeps working, because a StrEnum member equals its own value, and
two things silently stop working:

* `row.bank_state is BankState.REVERTED` is False for a row that came from
  the database and True for one just built by the parser;
* `row.bank_state in {BankState.SETTLED}` is False, because `Enum.__hash__`
  hashes the member, not the string.

Both are exactly the shape the balance rules are written in, and both fail
quietly in the direction of counting the wrong money. So the coercion belongs
in the column, once, rather than in every caller's comparison.

The stored representation does not change - it is the same string it always
was - so this needs no migration.
"""

from enum import StrEnum

from sqlalchemy import String
from sqlalchemy.types import TypeDecorator


class StrEnumType(TypeDecorator):
    """Stores a StrEnum as its value and hands back the member."""

    impl = String
    cache_ok = True

    def __init__(self, enum_class: type[StrEnum], length: int = 20):
        self.enum_class = enum_class
        super().__init__(length=length)

    def process_bind_param(self, value, dialect) -> str | None:
        if value is None:
            return None
        # Coerced through the enum on the way in too, so a typo'd literal
        # cannot reach the column and come back as an unknown member.
        return str(self.enum_class(value))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        # A stored value outside the enum is a broken invariant, not bad user
        # input: it means a migration or a write path put something there the
        # application does not know. Let it raise - that is a 500 with a
        # traceback, which is what finds it.
        return self.enum_class(value)
