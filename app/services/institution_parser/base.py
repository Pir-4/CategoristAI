from abc import ABC, abstractmethod
from typing import Any, ClassVar

import structlog
from pydantic import ValidationError

from app.core import ErrorCode, SkipReason, settings
from app.core.exceptions import RowError, UploadError
from app.models import Account, Transaction
from app.schemas.upload import UploadIssue

from .rows import CsvRow, ParsedTransaction, ParseOutcome

logger = structlog.get_logger(__name__)


def _issue(
    row: CsvRow,
    code: ErrorCode | SkipReason,
    message: str,
    field_name: str | None = None,
    details: dict[str, Any] | None = None,
) -> UploadIssue:
    return UploadIssue(
        row_number=row.number,
        line_number=row.line,
        code=code,
        message=message,
        field_name=field_name,
        row=row.data,
        details=details,
    )


def format_validation_error(exc: ValidationError) -> tuple[str, str | None]:
    """Collapse a multi-line pydantic error into one readable sentence."""
    parts: list[str] = []
    first_field: str | None = None
    for error in exc.errors():
        location = ".".join(str(item) for item in error["loc"]) or "row"
        if first_field is None:
            first_field = location
        parts.append(f"{location}: {error['msg']}")
    return "; ".join(parts), first_field


class InstitutionParserBase(ABC):
    PRODUCTS: ClassVar[frozenset[str]] = frozenset()
    """The containers this institution exports, spelled as it spells them.

    Declared here, beside the code that reads the institution's files,
    because that is the only place the vocabulary is actually known. An
    Account's product is checked against this set when it is created, so a
    typo is refused at creation rather than becoming an import that silently
    takes nothing in.
    """

    def __init__(self, account: Account, accounts: list[Account]):
        self.account = account
        """The account this upload is going into. Rows are filtered against
        its product and checked against its currency."""

        self.accounts = accounts
        """Every account this user owns - what makes a transfer internal."""

        self.row_model: Any = None

    def parse(self, rows: list[CsvRow]) -> ParseOutcome:
        """Parse every row. A single bad row never aborts the import."""
        outcome = ParseOutcome()
        max_logged = settings.upload.max_logged_failures

        for row in rows:
            log = logger.bind(row_number=row.number, line_number=row.line)
            try:
                # Decide first, parse second. A row that is not this account's
                # is dropped before the rest of it is validated: a real export
                # carries hundreds of rows of another product whose fields do
                # not all fit this account's row model, and failing them would
                # blame the owner for rows we were never going to import.
                reason = self.check_to_skip_tr(row)
                if reason is not None:
                    log.debug(
                        "csv.row.skipped", reason=str(reason), row=row.data
                    )
                    issue = _issue(row, reason, f"Row skipped: {reason}")
                    if reason is SkipReason.FOREIGN_PRODUCT:
                        outcome.foreign_product.append(issue)
                    else:
                        outcome.skipped.append(issue)
                    continue

                transaction = self.parse_row(row)
                # Set here, once: this is the only use of the raw row, which is
                # the archive of what the bank sent and not a source the
                # parsing logic reads.
                transaction.raw_data = dict(row.data)
                transaction.statement_position = row.number
                outcome.parsed.append(ParsedTransaction(row, transaction))
                log.debug(
                    "csv.row.parsed",
                    merchant=transaction.merchant,
                    amount=str(transaction.amount),
                    transaction_type=str(transaction.transaction_type),
                )

            except UploadError:
                # Not a tier: a file-level verdict that happens to be reached
                # from a row - the statement is in the wrong currency, so the
                # remaining rows are no more importable than this one. It must
                # escape before tier 3 misfiles it as our bug. Logged by the
                # handler that raised it, which knows which row it was.
                raise

            except RowError as ex:
                # Tier 1: a described data problem. No traceback needed.
                if len(outcome.failed) < max_logged:
                    log.warning(
                        "csv.row.failed", row=row.data, **ex.log_fields()
                    )
                outcome.failed.append(
                    _issue(row, ex.code, ex.message, details=ex.context)
                )

            except ValidationError as ex:
                # Tier 2: pydantic rejected the row - bad data, not a bug.
                message, field_name = format_validation_error(ex)
                if len(outcome.failed) < max_logged:
                    log.warning(
                        "csv.row.failed",
                        row=row.data,
                        error_code=str(ErrorCode.ROW_VALIDATION_FAILED),
                        reason=message,
                    )
                outcome.failed.append(
                    _issue(
                        row,
                        ErrorCode.ROW_VALIDATION_FAILED,
                        message,
                        field_name=field_name,
                    )
                )

            except Exception:
                # Tier 3: OUR BUG. Keep the traceback, keep importing, and
                # never let the stacktrace reach the client.
                log.exception("csv.row.crashed", row=row.data)
                outcome.failed.append(
                    _issue(
                        row,
                        ErrorCode.ROW_INTERNAL_ERROR,
                        "Internal error while processing this row",
                    )
                )

        return outcome

    def prepare(self, header: list[str]) -> None:
        """Decide the row format once for the whole file."""
        self.row_model = self.detect_format(header)

    @abstractmethod
    def detect_format(self, header: list[str]) -> Any:
        """Pick the row model for this file or raise UnknownCsvFormatError."""

    @abstractmethod
    def parse_row(self, row: CsvRow) -> Transaction:
        """Validate the row and map it to an unsaved Transaction. `raw_data`
        is filled in by the caller."""

    @abstractmethod
    def check_to_skip_tr(self, row: CsvRow) -> SkipReason | None:
        """Decide whether to leave the row out, before it is parsed."""
