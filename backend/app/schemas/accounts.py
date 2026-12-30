from datetime import date
from typing import Annotated
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    ValidationError,
)

from app.core import Currency, Institution

from .balances import StatedBalance
from .partial_update import PartialUpdate
from .text import Storable

# The owner's own label. Bounded by the column, String(30), after stripping,
# on both write paths: a name of spaces alone is refused, not stored.
AccountName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=30),
    Storable,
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
    str,
    StringConstraints(strip_whitespace=True, min_length=3, max_length=100),
    Storable,
]
_ALIAS = TypeAdapter(Alias)


def can_be_alias(name: str) -> bool:
    """Whether a name a statement carries is accepted as an Alias as it is.
    Asked of the type itself, so the two can never differ."""
    try:
        _ALIAS.validate_python(name)
    except ValidationError:
        return False
    return True


# The list one Account has. A repeated name says nothing the first did not.
Aliases = Annotated[
    list[Alias], AfterValidator(lambda names: list(dict.fromkeys(names)))
]

ALIASES_DESCRIPTION = (
    "The names other statements use for this account, matched "
    "case-sensitively as part of a transfer's description: a pocket's name "
    "after its currency ('GBP Savings'), the joint "
    "account's own label in the personal export ('Transfer to <label>'), "
    "or the owner's name in the joint export ('Transfer from <name>'). A "
    "transfer naming another of your accounts this way is internal, whenever "
    "it was uploaded: a change here is applied to the transfers already "
    "saved. Refused if one that would become internal belongs to a "
    "reimbursement, or has a category and `clear_categories` is not sent. Two "
    "accounts may share an alias."
)


FILING_START_DESCRIPTION = (
    "The day you file transactions under categories from. Those made earlier, "
    "whenever the bank booked them, stay in the history and are not counted "
    "as left to file. Without one the account is filed from its beginning."
)


class AliasAgreement(BaseModel):
    """The owner's word that new Aliases may erase filing done by hand. A
    part of the request that brings the Aliases, not of the Account: nothing
    of it is stored, and without a change of Aliases it does nothing."""

    clear_categories: bool = Field(
        default=False,
        description=(
            "Agree to clear the categories of the transfers these aliases "
            "make internal. Removing the aliases later does not bring them "
            "back."
        ),
    )
    categorised_fingerprint: str | None = Field(
        default=None,
        description=(
            "The preview's, to agree to exactly the transfers and categories "
            "it was about: anything filed since then is refused rather than "
            "cleared. Left out, the agreement covers whatever is in the way."
        ),
    )


class AccountCreate(AliasAgreement):
    model_config = ConfigDict(extra="forbid")

    name: AccountName
    institution: Institution
    aliases: Aliases = Field(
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

    opening_balance: StatedBalance | None = Field(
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
    filing_start: date | None = Field(
        default=None,
        title="Filing start",
        description=FILING_START_DESCRIPTION,
    )


class AccountResponse(BaseModel):
    id: UUID
    name: str
    institution: Institution
    aliases: list[str]
    currency: Currency
    product: str
    is_active: bool
    filing_start: date | None = Field(description=FILING_START_DESCRIPTION)
    draft_batch_id: UUID | None = Field(
        default=None,
        description=(
            "The account's open draft, to be confirmed or discarded before "
            "the next upload. Absent when it has none."
        ),
    )

    @classmethod
    def of(cls, view) -> AccountResponse:
        """Build from an `AccountView`: every endpoint that answers with an
        Account also says which Draft it has open."""
        account = view.account
        return cls(
            id=account.id,
            name=account.name,
            institution=account.institution,
            aliases=account.aliases,
            currency=account.currency,
            product=account.product,
            is_active=account.is_active,
            filing_start=account.filing_start,
            draft_batch_id=view.draft_batch_id,
        )


class LeftToFileResponse(BaseModel):
    """How many of an account's transactions still need a category. Not a
    field of the account, so that filing one reads only the numbers again."""

    account_id: UUID
    count: int


class AccountUpdate(AliasAgreement, PartialUpdate):
    """A partial update: a field left out stays as it is. An explicit `null`
    clears `filing_start`; on any other field it changes nothing."""

    model_config = ConfigDict(extra="forbid")

    name: AccountName | None = None
    # The whole list: `[]` clears it, leaving it out keeps it.
    aliases: Aliases | None = Field(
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
    filing_start: date | None = Field(
        default=None,
        title="Filing start",
        description=(
            f"{FILING_START_DESCRIPTION} null clears it. Left out, it stays "
            "as it is."
        ),
    )
    # institution, currency and product are not editable: they are what
    # already-imported rows were read, filtered and chained against, so
    # changing one would make the account's existing history mean something
    # different. The product is also validated against its institution only
    # once, at creation.

    clearable = frozenset({"filing_start"})
