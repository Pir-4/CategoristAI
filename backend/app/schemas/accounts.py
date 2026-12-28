from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.core import Currency, Institution

# The owner's own label. Bounded by the column, String(30), after stripping,
# on both write paths: a name of spaces alone is refused, not stored.
AccountName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=30),
    Field(
        title="Account name",
        description=(
            "Your own label. Two accounts may share one; it is never used to "
            "recognise the account in a statement."
        ),
    ),
]

# One name another statement uses for an account. Stripped, and at least
# three characters: the match is a substring test, so a blank alias would be
# found in every description, and one letter in almost every one.
Alias = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=3, max_length=100)
]

# Bounded by the column, Numeric(12, 2). Signed: an account can be adopted
# while overdrawn.
OpeningBalance = Annotated[Decimal, Field(max_digits=12, decimal_places=2)]

ALIASES_DESCRIPTION = (
    "The names other statements use for this account, matched "
    "case-sensitively as part of a transfer's description: a pocket's name "
    "after its currency ('GBP Savings'), the joint "
    "account's own label in the personal export ('Transfer to <label>'), "
    "or the owner's name in the joint export ('Transfer from <name>'). A "
    "transfer naming another of your accounts this way is internal. Applied "
    "to later uploads only. Two accounts may share an alias."
)


class AccountCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: AccountName
    institution: Institution
    aliases: list[Alias] = Field(
        default_factory=list, title="Aliases", description=ALIASES_DESCRIPTION
    )
    currency: Currency = Field(
        title="Currency",
        description=(
            "What this account is held in. Accounts in different currencies "
            "are never totalled together."
        ),
    )
    product: str = Field(
        min_length=1,
        max_length=30,
        title="Bank product",
        description=(
            "The bank's own name for this account's rows, spelled as the "
            "institution spells it ('Current', 'Savings' at Revolut). An "
            "upload imports only rows of this product. Which names are valid "
            "depends on the institution."
        ),
    )

    opening_balance: OpeningBalance | None = Field(
        default=None,
        title="Opening balance",
        description=(
            "What the account already held when you started tracking it. "
            "Leave it out for an account whose statement covers its whole "
            "life - it simply starts at zero. Requires a date."
        ),
    )
    opening_balance_date: date | None = Field(
        default=None,
        title="Opening balance date",
        description="The date the opening balance applies from.",
    )


class AccountResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    institution: Institution
    aliases: list[str]
    currency: Currency
    product: str
    is_active: bool


class AccountUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: AccountName | None = None
    # The whole list: `[]` clears it, leaving it out keeps it.
    aliases: list[Alias] | None = Field(
        default=None, title="Aliases", description=ALIASES_DESCRIPTION
    )
    is_active: bool | None = Field(
        default=None,
        description=(
            "false closes the account: it takes no uploads, keeps its "
            "history, and is still recognised as the other end of a "
            "transfer. Refused while a draft is open. true reopens it."
        ),
    )
    # institution, currency and product are not editable: they are what
    # already-imported rows were read, filtered and chained against, so
    # changing one would make the account's existing history mean something
    # different. The product is also validated against its institution only
    # once, at creation.
