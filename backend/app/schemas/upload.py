from typing import Any
from uuid import UUID

from pydantic import BaseModel

from app.core import ErrorCode, SkipReason


class UploadIssue(BaseModel):
    """One row that was not imported, and why."""

    row_number: int | None = None
    line_number: int | None = None
    code: ErrorCode | SkipReason
    message: str
    field_name: str | None = None
    row: dict[str, str | None] | None = None
    """The statement row as it arrived, for the owner to recognise it by. A
    row left out has no Transaction to archive it, so this is the only copy.
    Absent for a duplicate: the Account already holds that row."""

    transaction_id: UUID | None = None
    """The Transaction a duplicate repeats: what the owner recognises it by.
    Absent for every other row, and in reports stored before it was kept."""

    details: dict[str, Any] | None = None


class UploadCounters(BaseModel):
    total_rows: int = 0
    parsed: int = 0
    saved: int = 0
    updated: int = 0
    """Payments the Account held as pending that this statement settles or
    reverts, once the batch is confirmed. Not among `duplicates`."""

    duplicates: int = 0
    skipped: int = 0
    """Rows of this account that were deliberately left out, such as a
    pending refund. Their reasons are listed in `UploadReport.skipped`."""

    foreign_product: int = 0
    """Rows that belong to another Product of the same export - a savings
    block inside a current-account statement. Counted on their own rather
    than as skips: they are not this account's rows at all, and a real
    export carries them by the dozen, so listing each one would only bury
    the skips that need the owner's attention."""

    failed: int = 0


class UploadReport(BaseModel):
    """What became of every row of one statement.

    The upload answers with it and the Batch keeps it, so it is one shape,
    made and cut to size once. What a Batch holds was written by the version
    of the app that took the upload in: a field added here needs a default,
    and one renamed or removed, or an `ErrorCode` or `SkipReason` renamed,
    needs a migration of the reports already stored.
    """

    counters: UploadCounters
    """Exact, whatever was cut from the lists below."""

    has_internal_errors: bool
    """Some row failed on a bug of ours rather than on bad data."""

    issues_truncated: bool
    """Some list below is shorter than its counter."""

    duplicates: list[UploadIssue]
    skipped: list[UploadIssue]
    failed: list[UploadIssue]
