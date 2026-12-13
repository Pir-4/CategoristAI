import re
from datetime import datetime
from decimal import Decimal
from typing import ClassVar

import structlog
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core import BankState, SkipReason, TransactionType
from app.core.exceptions import (
    DescriptionRuleMissingError,
    SavingAmountMissingError,
    StatementCurrencyMismatchError,
    UnexpectedRowModelError,
    UnknownCsvFormatError,
    UnknownRowStateError,
    UnknownSavingOperationError,
    UnknownTransactionTypeError,
)
from app.models import Transaction

from .base import InstitutionParserBase
from .rows import CsvRow

logger = structlog.get_logger(__name__)

MERCHANT_MAX_LENGTH = 150

COMPLETED_STATES = ("COMPLETED", "REVERTED")
# Card payments already move the balance while pending - they must be counted.
PENDING_ALLOWED_TYPES = ("Card Payment",)

# What the export's State column means in terms of what the money did.
# "COMPLETED" is the only one that settled; "REVERTED" never moved money at
# all, which is why it must be excluded from every balance.
BANK_STATES: dict[str, BankState] = {
    "COMPLETED": BankState.SETTLED,
    "PENDING": BankState.PENDING,
    "REVERTED": BankState.REVERTED,
}


# A comma followed by one or two digits, and nothing else that could be a
# separator. Narrow on purpose: "-8,89" can only mean pounds and pence, but
# "1,234" is a thousand in one locale and a fraction in another, and money is
# never guessed - it is left as it is and fails validation with the row named.
DECIMAL_COMMA = re.compile(r"-?\d+,\d{1,2}")


def accept_decimal_comma(value: object) -> object:
    """Read "12,50" as "12.50"; hand everything else on untouched.

    The bank's own export writes a decimal point. A statement opened and
    re-saved in a spreadsheet with a comma locale writes a comma, and the
    owner cannot tell afterwards which of their files went through one - so
    both spellings of the same money must read the same.
    """
    if isinstance(value, str) and DECIMAL_COMMA.fullmatch(value.strip()):
        return value.strip().replace(",", ".")
    return value


class RevolutRow(BaseModel):
    @classmethod
    def matches(cls, header: list[str]) -> bool:
        aliases = {f.alias for f in cls.model_fields.values() if f.alias}
        return aliases.issubset(set(header))


class RevolutRowRouting(BaseModel):
    """The four columns that decide whether a row is imported at all.

    Validated on their own, before the rest of the row. A row of another
    product is dropped on its Product alone - the owner's real export carries
    hundreds of savings rows whose other fields do not fit the current-account
    row - so the decision cannot wait for a full validation it would fail.
    Typed all the same, so the decision reads fields rather than raw strings
    out of `row.data`.
    """

    model_config = ConfigDict(populate_by_name=True)

    transaction_type: str = Field(alias="Type")
    product: str = Field(alias="Product")
    currency: str = Field(alias="Currency")
    state: str = Field(alias="State")


class RevolutAccountRow(RevolutRow):
    model_config = ConfigDict(populate_by_name=True)

    transaction_type: str = Field(alias="Type")
    start_date: datetime = Field(alias="Started Date")
    completed_date: datetime | None = Field(alias="Completed Date")
    description: str = Field(alias="Description")
    amount: Decimal = Field(alias="Amount")
    fee: Decimal = Field(alias="Fee")
    currency: str = Field(alias="Currency")
    state: str = Field(alias="State")
    balance: Decimal | None = Field(alias="Balance")
    product: str = Field(alias="Product")

    @field_validator("start_date", "completed_date", mode="before")
    @classmethod
    def pad_single_digit_hour(cls, v):
        # Completed Date is blank for rows that never completed (e.g. REVERTED)
        if not v:
            return None
        # Revolut export sometimes omits the leading zero on the hour,
        # e.g. "2026-04-28 7:48:25" instead of "2026-04-28 07:48:25"
        pattern = r"^(\d{4}-\d{2}-\d{2}) (\d):(\d{2}:\d{2})$"
        return re.sub(pattern, r"\1 0\2:\3", v)

    @field_validator("amount", "fee", mode="before")
    @classmethod
    def decimal_comma(cls, v):
        return accept_decimal_comma(v)

    @field_validator("balance", mode="before")
    @classmethod
    def empty_balance_to_none(cls, v):
        # Balance is blank for rows that never completed (e.g. REVERTED)
        return accept_decimal_comma(v) or None


class RevolutSavingRow(RevolutRow):
    model_config = ConfigDict(populate_by_name=True)

    date: datetime = Field(alias="Date")
    description: str = Field(alias="Description")
    money_out: Decimal | None = Field(alias="Money out")
    money_in: Decimal | None = Field(alias="Money in")
    balance: Decimal = Field(alias="Balance")

    @field_validator("date", mode="before")
    @classmethod
    def parse_date(cls, v):
        # Revolut export sometimes spells September as "Sept" instead of "Sep"
        v = re.sub(r"\bSept\b", "Sep", v)
        return datetime.strptime(v, "%d %b %Y")

    @field_validator("money_in", "money_out", mode="before")
    @classmethod
    def clean_amount(cls, v):
        if not v:
            return None
        cleaned = re.sub(r"[^\d.]", "", v)  # digits and dot only
        return Decimal(cleaned) if cleaned else None

    @field_validator("balance", mode="before")
    @classmethod
    def clean_balance(cls, v):
        return re.sub(r"[^\d.]", "", v)


class RevolutParser(InstitutionParserBase):
    # Spelled exactly as the export spells them: the product filter is a
    # literal comparison against the file's own column.
    PRODUCTS: ClassVar[frozenset[str]] = frozenset({"Current", "Savings"})

    ROW_MODELS: ClassVar[tuple[type[RevolutRow], ...]] = (
        RevolutAccountRow,
        RevolutSavingRow,
    )

    def detect_format(self, header: list[str]) -> type[RevolutRow]:
        for model in self.ROW_MODELS:
            if model.matches(header):
                logger.debug("csv.format.detected", row_format=model.__name__)
                return model
        raise UnknownCsvFormatError(
            headers=header,
            known_formats=[m.__name__ for m in self.ROW_MODELS],
        )

    def parse_row(self, row: CsvRow) -> Transaction:
        return self.map_to_transaction(self.row_model(**row.data))

    def check_to_skip_tr(self, row: CsvRow) -> SkipReason | None:
        if self.row_model is not RevolutAccountRow:
            # A savings export is one vault's own file: it has neither a
            # Product column to filter on nor a State column to read.
            return None

        typed = RevolutRowRouting.model_validate(dict(row.data))

        # Product first, and before anything else that could fail. A row of
        # another product is none of this account's business, so its state,
        # its type, its currency and the shape of its other fields are all
        # irrelevant - reporting any of them would blame the user for a row
        # we are dropping anyway.
        if typed.product != self.account.product:
            return SkipReason.FOREIGN_PRODUCT

        currency = typed.currency
        if currency != self.account.currency:
            # File level: an account holds one currency, so a surviving row
            # in another one means this file belongs to a different account.
            # Importing the rest would build a chain out of two currencies.
            error = StatementCurrencyMismatchError(
                row_number=row.number,
                line_number=row.line,
                statement_currency=currency,
                account_currency=str(self.account.currency),
            )
            # Logged here, where the row is still in hand. The outer handler
            # sees only the exception and could not say which row it was.
            # row_number and line_number ride in on log_fields(): they are
            # already in the error's context, and passing them again here is
            # a duplicate keyword, not a belt and braces.
            logger.warning("csv.file.rejected", **error.log_fields())
            raise error

        state = typed.state
        if not state or state in COMPLETED_STATES:
            return None

        if state == "PENDING":
            if typed.transaction_type in PENDING_ALLOWED_TYPES:
                return None
            if typed.transaction_type == "Card Refund":
                return SkipReason.PENDING_REFUND

        raise UnknownRowStateError(state=state, row_type=typed.transaction_type)

    def map_to_transaction(self, tr: RevolutRow) -> Transaction:
        if isinstance(tr, RevolutAccountRow):
            return self.map_account_to_transaction(tr)
        if isinstance(tr, RevolutSavingRow):
            return self.map_saving_acc_to_transaction(tr)

        raise UnexpectedRowModelError(model=type(tr).__name__)

    def map_account_to_transaction(self, tr: RevolutAccountRow) -> Transaction:
        transaction_type = self.get_transaction_type(tr)
        description = self.edit_description(transaction_type, tr.description)
        bank_state = self.get_bank_state(tr.state)
        return Transaction(
            start_date=tr.start_date,
            completed_date=tr.completed_date or tr.start_date,
            amount=tr.amount,
            fee=tr.fee,
            transaction_type=transaction_type,
            merchant=description[:MERCHANT_MAX_LENGTH],
            bank_state=bank_state,
            # The Balance column is the *booked* chain, so it is only a
            # reference for a row the bank has settled. Revolut leaves it
            # blank on pending and reverted rows anyway; this makes that a
            # rule rather than a coincidence of the export.
            reported_balance=(
                tr.balance if bank_state is BankState.SETTLED else None
            ),
        )

    def map_saving_acc_to_transaction(
        self, tr: RevolutSavingRow
    ) -> Transaction:
        transaction_type = self.get_saving_transaction_type(tr)
        amount = self.get_amount_saving_transaction(tr)
        return Transaction(
            start_date=tr.date,
            completed_date=tr.date,
            amount=amount,
            # Explicit: the column default only applies at INSERT, so leaving
            # this None would put the string "None" into the dedup hash.
            fee=Decimal(0),
            transaction_type=transaction_type,
            merchant=tr.description[:MERCHANT_MAX_LENGTH],
            # The savings export has no State column: a row is in it because
            # it happened. Settled by construction, not by assumption.
            bank_state=BankState.SETTLED,
            # It does carry a Balance, but it is the vault's own running
            # figure and not comparable row by row against the account chain,
            # so it is archived in raw_data and not promoted to a reference.
            reported_balance=None,
        )

    def get_transaction_type(self, in_tr: RevolutAccountRow) -> TransactionType:
        if in_tr.transaction_type == "Transfer":
            # Both ends must be Accounts the user tracks (ADR-0004). The
            # other end is recognised by any name it goes by; the upload
            # account itself is never the other end, so its own alias in its
            # own row - its owner's name, say - stays a transfer to a person.
            if any(
                name in in_tr.description
                for account in self.accounts
                if account is not self.account
                for name in (account.institution_acc_name, *account.aliases)
            ):
                return TransactionType.INTERNAL_TRANSFER
            return TransactionType.EXTERNAL_TRANSFER
        if in_tr.transaction_type == "Charge":
            return TransactionType.EXPENSE
        if in_tr.amount > 0:
            return TransactionType.INCOME
        if in_tr.amount < 0:
            return TransactionType.EXPENSE

        raise UnknownTransactionTypeError(
            raw_type=in_tr.transaction_type, amount=str(in_tr.amount)
        )

    @staticmethod
    def get_bank_state(state: str) -> BankState:
        bank_state = BANK_STATES.get(state)
        if bank_state is None:
            # Unreachable via parse(): check_to_skip_tr rejects every state
            # that is not in this map before a row is ever mapped. Kept as a
            # guard rather than a silent default, so that adding a state to
            # COMPLETED_STATES and forgetting it here fails loudly.
            raise UnknownRowStateError(state=state)
        return bank_state

    @staticmethod
    def get_saving_transaction_type(
        in_tr: RevolutSavingRow,
    ) -> TransactionType:
        if in_tr.description == "Gross Interest":
            return TransactionType.INTEREST
        if in_tr.description in ("Withdrawal", "Deposit"):
            return TransactionType.INTERNAL_TRANSFER
        raise UnknownSavingOperationError(description=in_tr.description)

    @staticmethod
    def get_amount_saving_transaction(in_tr: RevolutSavingRow) -> Decimal:
        if in_tr.description in ("Gross Interest", "Deposit"):
            if in_tr.money_in is None:
                raise SavingAmountMissingError(
                    description=in_tr.description, column="Money in"
                )
            return in_tr.money_in
        if in_tr.description == "Withdrawal":
            if in_tr.money_out is None:
                raise SavingAmountMissingError(
                    description=in_tr.description, column="Money out"
                )
            return -1 * in_tr.money_out
        raise UnknownSavingOperationError(description=in_tr.description)

    @staticmethod
    def edit_description(tr_type: TransactionType, description: str) -> str:
        if tr_type == TransactionType.EXPENSE:
            return description

        if tr_type == TransactionType.INCOME:
            return re.sub(
                r"^Payment\s+(From)\s+",
                "",
                description,
                flags=re.IGNORECASE,
            )

        if tr_type in (
            TransactionType.INTERNAL_TRANSFER,
            TransactionType.EXTERNAL_TRANSFER,
        ):
            return re.sub(
                r"^(Transfer\s+)?(To|From)\s+",
                "",
                description,
                flags=re.IGNORECASE,
            )

        raise DescriptionRuleMissingError(
            transaction_type=str(tr_type), description=description
        )
