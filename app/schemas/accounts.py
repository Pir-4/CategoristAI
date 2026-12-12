from datetime import date
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core import Currency, Institution


class AccountCreate(BaseModel):
    name: str = Field(min_length=5, max_length=30, title="Account name")
    institution: Institution
    institution_acc_name: str = Field(
        max_length=100,
        title="Institution account name",
        description=(
            "Name used by the institution in transaction descriptions "
            "to identify this account (e.g. 'GBP Savings')"
        ),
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

    opening_balance: Decimal | None = Field(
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
    institution_acc_name: str
    currency: Currency
    product: str
    is_active: bool


class AccountUpdate(BaseModel):
    name: str | None = None
    institution: Institution | None = None
    institution_acc_name: str | None = None
    is_active: bool | None = None
    # currency and product are not editable: both are what already-imported
    # rows were filtered and chained against, so changing either would make
    # the account's existing history mean something different.
