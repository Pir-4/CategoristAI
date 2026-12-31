import datetime as dt
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4, uuid7

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.core import (
    BankState,
    BatchStatus,
    CategoryKind,
    Currency,
    Institution,
    MissingPaymentAnswer,
    TransactionStatus,
    TransactionType,
)

from .base import BaseModel
from .types import StrEnumType


class Account(BaseModel):
    """One bank product, in one currency, at one institution.

    Not one statement file: a single export can carry several products, each
    with its own independent balance chain, and folding them together would
    add money that does not exist.
    """

    __tablename__ = "accounts"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(30))
    """The owner's own label. Free to change and to repeat, and never used to
    recognise the Account in a statement: `aliases` does that."""

    aliases: Mapped[list[str]] = mapped_column(
        ARRAY(String(100)), server_default=text("'{}'")
    )
    """The names other statements use for this account (ADR-0004): the joint
    export names the personal account by its owner, the personal export names
    the joint account by a label of its own. A transfer naming one of these
    in another Account's statement is internal, whenever it was imported: a
    write that changes this list re-decides the transfers already saved
    (`alias_service`). The only thing an Account is recognised by; two
    Accounts may share one.

    The empty-array server default is what lets an INSERT that does not know
    this column - older code, raw SQL - keep working."""

    institution: Mapped[Institution] = mapped_column(
        StrEnumType(Institution, 20)
    )

    currency: Mapped[Currency] = mapped_column(StrEnumType(Currency, 3))
    """What this account is held in. Two accounts in different currencies are
    never added together; conversion is a later phase."""

    product: Mapped[str] = mapped_column(String(30))
    """The bank's own container name for this account's rows.

    A plain string, not an enum: what counts as a product is the institution's
    own vocabulary ("Current" and "Savings" at one bank, something else at the
    next), so a single global set would let a Revolut account be created with
    another bank's word. The set that is valid here is declared by the parser
    for this account's institution and checked when the account is created.

    The importer filters an upload against this, which is why it is stored
    rather than guessed from the file: in the owner's real export the foreign
    block comes *first*, so a first-block heuristic picks the wrong one.
    """

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    is_active: Mapped[bool] = mapped_column(default=True)
    """False once the owner has closed the Account (GLOSSARY: Account). It
    then takes no uploads, but keeps its history and is still recognised as
    the other end of an Internal Transfer."""

    filing_start: Mapped[dt.date | None] = mapped_column(Date)
    """The day the owner files this Account's Transactions from (GLOSSARY:
    Filing Start), compared with their Purchase Day; none means from the
    beginning. It decides what is left to file and nothing else: moving it
    changes no Transaction."""

    position: Mapped[int | None] = mapped_column()
    """Its place in the owner's list; none until they arrange it
    (`services/arrangement.py`)."""


class OutsideName(BaseModel):
    """A name the owner said is not one of their Accounts (GLOSSARY: Outside
    Name), so it is not offered as an Alias again.

    A row of its own rather than a list on the User: two tabs marking names
    at once cannot overwrite each other. Nothing about a transfer is decided
    from it.
    """

    __tablename__ = "outside_names"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id"), primary_key=True
    )
    name: Mapped[str] = mapped_column(String(150), primary_key=True)
    """The whole text of a transfer, `Transaction.merchant` as it is stored.
    Never logged: it is often a person's name."""


class CategoryGroup(BaseModel):
    """A heading over several Categories (GLOSSARY: Category Group).

    One level: a group holds Categories, never groups. Nothing is filed under
    it, so unlike a Category it is deleted rather than archived.
    """

    __tablename__ = "category_groups"
    __table_args__ = (
        # One name whatever its case, decided by the database: see Category.
        Index(
            "uq_category_groups_user_id_lower_name",
            "user_id",
            text("lower(name)"),
            unique=True,
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(30))
    position: Mapped[int | None] = mapped_column()
    """Its place among the owner's groups; none until they arrange them
    (`services/arrangement.py`)."""


class Category(BaseModel):
    __tablename__ = "categories"
    __table_args__ = (
        # A name is unique per user whatever its case: "Groceries" and
        # "groceries" are one Category, archived or not. The name is
        # stored as the owner wrote it, minus surrounding whitespace, which
        # the request schema strips; the index compares it lower-cased.
        # Decided by the database, not a read-then-write check in Python,
        # which two concurrent requests would both pass.
        Index(
            "uq_categories_user_id_lower_name",
            "user_id",
            text("lower(name)"),
            unique=True,
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str] = mapped_column(String(30))
    description: Mapped[str | None] = mapped_column()
    group_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("category_groups.id", ondelete="SET NULL")
    )
    """The Category Group it is listed under, or none. Emptied by the
    database when the group is deleted, so no write path can forget to."""
    position: Mapped[int | None] = mapped_column()
    """Its place within its group, or among those in none; none until the
    owner arranges them (`services/arrangement.py`)."""
    kind: Mapped[CategoryKind] = mapped_column(
        StrEnumType(CategoryKind, 20), server_default=CategoryKind.SPENDING
    )
    """Whether its money is spending, income or savings (GLOSSARY: Category
    Kind, ADR-0008). Read whenever a total is made and copied nowhere, so
    changing it changes every total, past ones too, and no Transaction."""
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    is_active: Mapped[bool] = mapped_column(default=True)


class UploadBatch(BaseModel):
    """One statement file's worth of transactions, taken in as a unit.

    A batch is a Draft until it is confirmed: its rows exist, are editable,
    and count towards the figure shown for review, but not towards what the
    account is confirmed to be worth.
    """

    __tablename__ = "upload_batches"
    __table_args__ = (
        # At most one open draft per account - enforced by the database, not
        # by a read-then-write check in Python, which two concurrent uploads
        # would both pass. Partial, so confirmed batches are unconstrained.
        Index(
            "uq_upload_batches_one_draft_per_account",
            "account_id",
            unique=True,
            postgresql_where=text(f"status = '{BatchStatus.DRAFT}'"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"))
    status: Mapped[BatchStatus] = mapped_column(
        StrEnumType(BatchStatus, 20), default=BatchStatus.DRAFT
    )
    filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    report: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    """What became of every row of the file, as the upload told the owner:
    an `UploadReport`, written once and never changed. The rows that did not
    make it have no Transaction, so nothing else remembers them. NULL for a
    batch uploaded before reports were kept.

    It holds statement rows, like `Transaction.raw_data`: never logged."""


class Reconciliation(BaseModel):
    """The record of one confirmation: what we computed, what each side said.

    Immutable. Editing an old transaction later does not rewrite it - it is
    evidence of what the owner saw at the time, not a cache of a calculation.
    """

    __tablename__ = "reconciliations"
    __table_args__ = (
        # One reconciliation per confirmation, and a batch is confirmed once.
        UniqueConstraint("batch_id"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"))
    batch_id: Mapped[UUID] = mapped_column(ForeignKey("upload_batches.id"))

    computed_booked: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    """What we derived for the booked view."""

    reported_booked: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    """The Reported Balance beside the last booked row. Absent when that row
    had none - the savings format has no per-row comparable figure."""

    computed_available: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    """What we derived once pending card payments are counted too."""

    reported_available: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    """What the owner read in their banking app and typed in."""

    booked_difference: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    available_difference: Mapped[Decimal] = mapped_column(Numeric(12, 2))

    reconciled_through: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=False), nullable=True
    )
    """The date the account's history is reconciled up to. Differs from
    `confirmed_at` in normal use: a statement downloaded on Sunday covers
    transactions up to Friday."""

    confirmed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


TRANSACTION_IDENTITY = (
    "account_id",
    "start_date",
    "merchant",
    "amount",
    "fee",
    "occurrence",
)
"""The columns that decide whether two rows are the same Transaction.

Written once: the unique constraint below, the occurrence numbering of a
statement and the duplicate check of an upload are all built from it, so the
rule cannot drift between them.
"""


@dataclass(frozen=True, slots=True)
class Spread:
    """The months a Spread Payment covers (GLOSSARY: Spread Payment)."""

    months: int
    first_month: dt.date
    """The first day of that month."""


class Transaction(BaseModel):
    """A single imported transaction.

    Identity — what counts as "the same transaction" — is expressed by the
    unique constraint below rather than by a hash computed in Python. Two rows
    clash only when every one of those columns is literally equal, so there is
    no digest to keep in sync and no chance of a collision silently dropping a
    real transaction. Changing the rule means changing the constraint, which
    Alembic detects and turns into a migration.
    """

    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint(*TRANSACTION_IDENTITY),
        CheckConstraint(
            "(spread_months IS NULL) = (spread_first_month IS NULL)",
            name="ck_transactions_spread_whole",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    account_id: Mapped[UUID] = mapped_column(ForeignKey("accounts.id"))

    batch_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("upload_batches.id"), nullable=True
    )
    """The upload this row arrived in, or NULL when it was not uploaded. For
    a payment that was pending, the one that said what became of it.

    Whether the row is confirmed is read from that batch's status rather than
    copied here: one fact, one place. The Opening Balance is entered by hand
    and belongs to no batch, so it is confirmed from the moment it exists.
    """

    occurrence: Mapped[int] = mapped_column(default=0)
    """How many identical-looking rows preceded this one in the same file.

    Bank exports carry no time of day for some products, so a statement can
    legitimately contain the same date/merchant/amount twice. This counter is
    what keeps those two rows distinct while staying stable on re-upload,
    because file order is stable.
    """

    statement_position: Mapped[int | None] = mapped_column(nullable=True)
    """Where this row sat in the file it was uploaded in - the 1-based data
    row number the owner would count.

    The only record of the bank's own order. A statement can book two rows in
    the same second, and neither date says which came first in the bank's
    running balance; the file does. NULL for anything not uploaded (the
    Opening Balance) and for rows imported before this was kept.
    """

    # Naive on purpose: a bank statement carries wall-clock local time with no
    # zone. Storing it in a tz-aware column would make Postgres attach the
    # session timezone on write and hand back a different value on read, which
    # breaks equality against the value the parser produced.
    start_date: Mapped[datetime] = mapped_column(DateTime(timezone=False))
    completed_date: Mapped[datetime] = mapped_column(DateTime(timezone=False))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    fee: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    merchant: Mapped[str] = mapped_column(String(150))
    transaction_type: Mapped[TransactionType] = mapped_column(
        StrEnumType(TransactionType, 20)
    )

    bank_state: Mapped[BankState] = mapped_column(
        StrEnumType(BankState, 20), default=BankState.SETTLED
    )
    """What the money did, according to the bank.

    Separate from `status` below, which is our own pipeline. A reverted
    transaction never moved money and is excluded from every balance, but it
    stays in the history and can still be categorised.
    """

    reported_balance: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 2), nullable=True
    )
    """The balance the bank printed beside this row.

    An observation, never recomputed from our data: it is the only reference
    that can catch our own import bugs. Absent on pending rows, reverted rows,
    anything entered by hand, and the savings format.
    """

    category_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("categories.id")
    )
    status: Mapped[TransactionStatus] = mapped_column(
        StrEnumType(TransactionStatus, 20),
        default=TransactionStatus.UNCATEGORIZED,
    )

    reimbursement_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("reimbursements.id"), index=True
    )
    """The Reimbursement this outgoing transfer belongs to, if any.

    A column on the Transaction rather than a link table, so a Transaction
    is in at most one Reimbursement by construction (ADR-0005). A transfer in
    one carries no Category of its own: its Status follows the group's
    settlement instead."""

    note: Mapped[str | None] = mapped_column(String(200))
    """The owner's own words on this Transaction (GLOSSARY: Note), or NULL.
    No statement writes it, and it is no part of the identity above. Never
    logged: it is private."""

    spread_months: Mapped[int | None] = mapped_column()
    """How many months the owner says this payment covers, or NULL when it is
    no Spread Payment. Read and written as `spread`, together with the first
    of them.

    Only a Transaction with a Category has it: whatever clears the Category
    clears this. No statement writes it, it is no part of the identity above,
    and no Balance reads it."""

    spread_first_month: Mapped[dt.date | None] = mapped_column(Date)
    """The first day of the first month it covers. Often not the month it was
    paid in: a year's rent can be paid ahead."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    raw_data: Mapped[dict] = mapped_column(JSON)

    @property
    def spread(self) -> Spread | None:
        if self.spread_months is None or self.spread_first_month is None:
            return None
        return Spread(self.spread_months, self.spread_first_month)

    @spread.setter
    def spread(self, spread: Spread | None) -> None:
        self.spread_months = None if spread is None else spread.months
        self.spread_first_month = None if spread is None else spread.first_month


class BankUpdate(BaseModel):
    """What a later statement says became of a pending payment.

    A row of an Upload Batch's file about a Transaction that was stored
    before it. Held beside the Batch while it is a Draft, applied to the
    Transaction when it is confirmed, and kept: it is how the Batch tells the
    rows it updated from the ones it added.
    """

    __tablename__ = "bank_updates"

    # A file names a Transaction once: that is what the identity means.
    batch_id: Mapped[UUID] = mapped_column(
        ForeignKey("upload_batches.id"), primary_key=True
    )
    transaction_id: Mapped[UUID] = mapped_column(
        ForeignKey("transactions.id"), primary_key=True
    )

    pending_merchant: Mapped[str] = mapped_column(String(150))
    """The name the payment was pending under, which the bank may have changed
    since. Applying the update overwrites it on the Transaction."""

    # Each means what the Transaction's column of the same name does.
    merchant: Mapped[str] = mapped_column(String(150))
    occurrence: Mapped[int] = mapped_column()
    statement_position: Mapped[int | None] = mapped_column()
    bank_state: Mapped[BankState] = mapped_column(StrEnumType(BankState, 20))
    completed_date: Mapped[datetime] = mapped_column(DateTime(timezone=False))
    reported_balance: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    raw_data: Mapped[dict] = mapped_column(JSON)


class MissingPayment(BaseModel):
    """A question a Draft asks: its file covers the day of this pending
    payment and does not have it. What became of it?

    Lives as long as the Draft. Confirming carries the answer out and
    discarding drops it, so either way the question is gone.
    """

    __tablename__ = "missing_payments"
    __table_args__ = (
        UniqueConstraint("batch_id", "same_as_id"),
        CheckConstraint(
            "(answer = 'same_payment') = (same_as_id IS NOT NULL)",
            name="ck_missing_payments_same_as_id",
        ),
    )

    batch_id: Mapped[UUID] = mapped_column(
        ForeignKey("upload_batches.id"), primary_key=True
    )
    transaction_id: Mapped[UUID] = mapped_column(
        ForeignKey("transactions.id"), primary_key=True
    )
    answer: Mapped[MissingPaymentAnswer] = mapped_column(
        StrEnumType(MissingPaymentAnswer, 20),
        default=MissingPaymentAnswer.STILL_PENDING,
    )
    """Not answered is the same as still pending: nothing changes."""

    same_as_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("transactions.id")
    )
    """The Transaction it is, when it is another one."""


class Reimbursement(BaseModel):
    """One or more outgoing external transfers paying someone back, with the
    purchases they paid for (GLOSSARY: Reimbursement, ADR-0005).

    Holds no totals and no settled flag: both are derived from the transfers
    and the purchases (`app/services/settlement.py`), as the Balance is. Its
    currency is its transfers' and is not stored either.
    """

    __tablename__ = "reimbursements"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    note: Mapped[str | None] = mapped_column(String(200))
    """The owner's own words for what the group paid back ("Weekend away"),
    for telling one Reimbursement from another. Free text, optional, and
    read by nothing but the owner."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ReimbursedPurchase(BaseModel):
    """One purchase inside a Reimbursement (GLOSSARY: Reimbursed Purchase).

    Not a Transaction: it moved no money on a tracked Account and never
    touches a Balance, but it counts in its Category on its own `date`.
    It stores no currency: it is in its Reimbursement's, at the amount
    actually paid back.
    """

    __tablename__ = "reimbursed_purchases"
    __table_args__ = (
        # A purchase is a cost. Money the other person got back reduces the
        # transfer instead (spec: Out of Scope, negative purchases).
        CheckConstraint(
            "amount > 0", name="ck_reimbursed_purchases_amount_positive"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid7)
    """Version 7, which grows with time: purchases of one day are listed by
    it, in the order they were entered."""

    reimbursement_id: Mapped[UUID] = mapped_column(
        ForeignKey("reimbursements.id"), index=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    """What the purchase cost, as a positive amount in its Reimbursement's
    currency, at the amount actually paid back. Positive by the check
    above, unlike a Transaction's signed amount: it is a cost, and the
    purchases of a group are summed against its transfers to settle it."""

    category_id: Mapped[UUID] = mapped_column(ForeignKey("categories.id"))
    """The Category the purchase counts in. Required: filing the money is
    why a purchase is listed, while the transfers that paid for it carry
    no Category of their own (ADR-0005)."""

    # Module-qualified: the column named `date` would shadow the type.
    date: Mapped[dt.date] = mapped_column(Date)
    """The day the purchase counts on in its Category. A calendar day the
    owner picks, not a moment, so no time and no zone."""

    merchant: Mapped[str | None] = mapped_column(String(150))
    """Where it was bought, if the owner says. Optional, unlike a
    Transaction's, which the bank always prints; the same width, so the two
    read alike side by side in a Category."""

    description: Mapped[str | None] = mapped_column(String(200))
    """What was bought, in the owner's words. Optional: the Category and the
    amount are what count."""
