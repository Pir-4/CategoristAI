from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from app.core import BatchStatus, ErrorCode, SkipReason

from .batches import DraftBalance
from .transactions import TransactionResponse


class UploadIssue(BaseModel):
    """One row that was not imported, and why."""

    row_number: int | None = None
    line_number: int | None = None
    code: ErrorCode | SkipReason
    message: str
    field_name: str | None = None
    row: dict[str, str | None] | None = None
    details: dict[str, Any] | None = None


class UploadCounters(BaseModel):
    total_rows: int = 0
    parsed: int = 0
    saved: int = 0
    duplicates: int = 0
    skipped: int = 0
    """Rows of this account that were deliberately left out, such as a
    pending refund. Their reasons are listed in `UploadResult.skipped`."""

    foreign_product: int = 0
    """Rows that belong to another Product of the same export - a savings
    block inside a current-account statement. Counted on their own rather
    than as skips: they are not this account's rows at all, and a real
    export carries them by the dozen, so listing each one would only bury
    the skips that need the owner's attention."""

    failed: int = 0


class UploadResult(BaseModel):
    """Result of one CSV upload, which lands as a Draft rather than history.

    `transactions` holds only the rows newly written to the database, so its
    length equals `counters.saved`, not `counters.total_rows`.

    `balance` is what the account *would* be worth once this batch is
    confirmed - the figure to compare against a banking app before deciding.
    Nothing here counts towards the account's confirmed balance until the
    batch is confirmed.
    """

    upload_id: str
    account_id: UUID
    batch_id: UUID
    batch_status: BatchStatus
    balance: DraftBalance
    counters: UploadCounters
    has_internal_errors: bool = False
    issues_truncated: bool = False
    transactions: list[TransactionResponse] = Field(default_factory=list)
    duplicates: list[UploadIssue] = Field(default_factory=list)
    skipped: list[UploadIssue] = Field(default_factory=list)
    failed: list[UploadIssue] = Field(default_factory=list)
