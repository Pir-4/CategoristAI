from datetime import datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core import Currency

from .accounts import Aliases
from .text import Storable


class AliasPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: UUID | None = Field(
        default=None,
        description=(
            "The account the aliases are for. Left out for one that is not "
            "created yet."
        ),
    )
    aliases: Aliases = Field(
        description="The whole list the account would have, not only new ones."
    )


class AliasNameCount(BaseModel):
    """A name statements use, and how many of the transfers that change
    carry it."""

    name: str
    transfers: int


class AliasConflictTransfer(BaseModel):
    """A filed transfer the change would make internal."""

    id: UUID
    account_id: UUID
    completed_date: datetime
    amount: Decimal
    currency: Currency
    merchant: str
    category_name: str | None
    reimbursement_id: UUID | None


class AliasConflicts(BaseModel):
    total: int = Field(description="How many there are, listed or not.")
    transfers: list[AliasConflictTransfer] = Field(
        description="The latest ones, capped when there are many."
    )


class AliasPreviewResponse(BaseModel):
    """What saving these aliases would do to the transfers already saved,
    drafts included."""

    to_internal: list[AliasNameCount] = Field(
        description=(
            "The names of the transfers that become internal, the most "
            "frequent first. The conflicting ones are counted here too."
        )
    )
    to_external: list[AliasNameCount] = Field(
        description="The same for the transfers that become external again."
    )
    categorised: AliasConflicts = Field(
        description=(
            "Transfers that would become internal but have a category. While "
            "there is one, saving needs `clear_categories`."
        )
    )
    categorised_fingerprint: str | None = Field(
        description=(
            "Stands for `categorised` in full, listed or not. Send it back "
            "with `clear_categories`. Null when there is none."
        )
    )
    in_reimbursement: AliasConflicts = Field(
        description=(
            "Transfers that would become internal but belong to a "
            "reimbursement. While there is one, saving is refused, whatever "
            "is agreed to."
        )
    )


class TransferNameResponse(BaseModel):
    """A name external transfers carry: another person, or an account of
    yours the app does not know by it yet. A statement does not tell which."""

    name: str
    transfers: int = Field(description="How many external transfers have it.")
    account_ids: list[UUID] = Field(
        description="The accounts whose statements carry it."
    )
    fits_bank_pattern: bool = Field(
        description=(
            "Whether it is spelled the way the bank names your own pockets "
            "(`alias_pattern`), so it is likely one."
        )
    )
    all_filed: bool = Field(
        description=(
            "Whether every one of these transfers has a category or belongs "
            "to a reimbursement."
        )
    )
    can_be_alias: bool = Field(
        description="False for one too short or too long to be an alias."
    )
    is_outside: bool = Field(
        description=(
            "Whether you said it is not one of your accounts. Then it need "
            "not be offered as an alias; it still can be one."
        )
    )


class OutsideNameUpdate(BaseModel):
    """What you say about one name. It changes no transfer."""

    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, Storable] = Field(
        max_length=150,
        description="The whole name, as the list of names spells it.",
    )
    is_outside: bool = Field(
        description=(
            "True: not one of your accounts, do not offer it as an alias in "
            "any statement. False takes that back."
        )
    )
