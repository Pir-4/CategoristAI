from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, ClassVar

import structlog
from pydantic import BaseModel, ValidationError

from app.core import Currency, ErrorCode, Institution, SkipReason, settings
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


# What the owner reads beside a row that was left out.
_SKIP_MESSAGES: dict[SkipReason, str] = {
    SkipReason.PENDING_REFUND: (
        "This refund is still pending. A later statement adds it, once the "
        "bank has completed it"
    ),
    SkipReason.FOREIGN_PRODUCT: "This row belongs to another product",
}


def format_validation_error(exc: ValidationError) -> tuple[str, list[str]]:
    """The columns a row was refused by: with the broken rule in one line for
    the log, and alone for the owner.

    The rule is pydantic's `type`, not its `msg`: a validator's own message
    can quote the value, and a shifted column puts a name there.
    """
    parts: list[str] = []
    columns: list[str] = []
    for error in exc.errors():
        location = ".".join(str(item) for item in error["loc"]) or "row"
        if location not in columns:
            columns.append(location)
        parts.append(f"{location}: {error['type']}")
    return "; ".join(parts), columns


@dataclass(frozen=True, slots=True)
class Product:
    """One of an institution's own containers (GLOSSARY: Product)."""

    name: str
    """Spelled exactly as the export spells it: rows are filtered by it."""

    alias_pattern: str | None = None
    """How this bank's other statements usually name an Account of this
    Product, with `{currency}` and `{name}` to fill in; None where there is
    no convention. Only ever a suggestion for the owner to accept: a wrong
    Alias silently makes somebody else's transfer internal."""


class StatementFormat(ABC):
    """One export layout of one institution: how its rows are routed and read.

    The seam a new bank, or a new export of a known bank, plugs into. A format
    answers two questions about one row - is it this account's to import, and
    what Transaction does it say - and `parse_rows` does everything else: the
    loop, the bookkeeping, and the three-tier handling of what goes wrong.

    A format reads rows; it does not decide what they mean across Accounts.
    Whether a transfer naming its other end is internal is decided once for
    every institution, by `internal_transfers` (ADR-0004).
    """

    ROW_MODEL: ClassVar[type[BaseModel]]
    """The pydantic model a row of this format validates against. Its field
    aliases are the column names the format is recognised by."""

    PRODUCTS: ClassVar[tuple[str, ...]]
    """The Products a file in this format can hold, by name. An Account of
    any other Product refuses the file as a whole."""

    NAMES_OTHER_END: ClassVar[bool]
    """Whether a transfer in this format says where the money went or came
    from. Where it does not, `to_transaction` alone decides that a transfer
    is internal, and no Alias ever changes it."""

    def __init__(self, account: Account):
        self.account = account
        """The account this upload is going into. Rows are filtered against
        its product and checked against its currency."""

    @classmethod
    def matches(cls, header: list[str]) -> bool:
        """Whether a file with this header is in this format."""
        columns = {
            field.alias
            for field in cls.ROW_MODEL.model_fields.values()
            if field.alias
        }
        return columns.issubset(header)

    @abstractmethod
    def skip_reason(self, row: CsvRow) -> SkipReason | None:
        """Decide whether to leave the row out, before it is validated."""

    @abstractmethod
    def to_transaction(self, row: CsvRow) -> Transaction:
        """Validate the row and map it to an unsaved Transaction. `raw_data`
        and `statement_position` are filled in by `parse_rows`."""


@dataclass(frozen=True, slots=True)
class InstitutionSpec:
    """Everything one bank declares: what an Account there can be, and how
    its statements are read. Creating an Account, the choices the UI offers
    and the import all read this one object."""

    institution: Institution
    name: str
    """What the owner knows the bank as."""

    currencies: tuple[Currency, ...]
    products: tuple[Product, ...]
    """The main one first, savings after it: Accounts are listed so until the
    owner arranges them (`product_rank`)."""
    formats: tuple[type[StatementFormat], ...]


def parse_rows(
    statement_format: StatementFormat, rows: list[CsvRow]
) -> ParseOutcome:
    """Parse every row. A single bad row never aborts the import.

    A row is logged by its number and what became of it, never by its
    content: a Description is often a person's name. The owner reads the
    content in the report, which keeps the whole row.
    """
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
            reason = statement_format.skip_reason(row)
            if reason is not None:
                log.debug("csv.row.skipped", reason=str(reason))
                issue = _issue(row, reason, _SKIP_MESSAGES[reason])
                if reason is SkipReason.FOREIGN_PRODUCT:
                    outcome.foreign_product.append(issue)
                else:
                    outcome.skipped.append(issue)
                continue

            transaction = statement_format.to_transaction(row)
            # Set here, once: this is the only use of the raw row, which is
            # the archive of what the bank sent and not a source the
            # parsing logic reads.
            transaction.raw_data = dict(row.data)
            transaction.statement_position = row.number
            outcome.parsed.append(ParsedTransaction(row, transaction))
            log.debug(
                "csv.row.parsed",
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
                log.warning("csv.row.failed", **ex.log_fields())
            outcome.failed.append(
                _issue(row, ex.code, ex.message, details=ex.context)
            )

        except ValidationError as ex:
            # Tier 2: pydantic rejected the row - bad data, not a bug.
            reason, columns = format_validation_error(ex)
            if len(outcome.failed) < max_logged:
                log.warning(
                    "csv.row.failed",
                    error_code=str(ErrorCode.ROW_VALIDATION_FAILED),
                    reason=reason,
                )
            outcome.failed.append(
                _issue(
                    row,
                    ErrorCode.ROW_VALIDATION_FAILED,
                    f"Could not read the value in: {', '.join(columns)}",
                    field_name=columns[0],
                    details={"columns": columns},
                )
            )

        except Exception:
            # Tier 3: OUR BUG. Keep the traceback, keep importing, and
            # never let the stacktrace reach the client.
            log.exception("csv.row.crashed")
            outcome.failed.append(
                _issue(
                    row,
                    ErrorCode.ROW_INTERNAL_ERROR,
                    "Internal error while processing this row",
                )
            )

    return outcome
