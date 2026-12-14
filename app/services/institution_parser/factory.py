"""Which institution reads a statement, and in which of its formats.

`parse_statement` is the whole interface for reading rows: the format is
detected from the header, once per file, and every row goes through it. A
caller never holds a half-configured parser.
"""

import structlog

from app.core.constants import Institution
from app.core.exceptions import (
    UnknownCsvFormatError,
    UnsupportedInstitutionError,
)
from app.models import Account

from . import revolut
from .base import StatementFormat, parse_rows
from .rows import ParsedCsv, ParseOutcome

logger = structlog.get_logger(__name__)

_PRODUCTS: dict[Institution, frozenset[str]] = {
    Institution.REVOLUT: revolut.PRODUCTS,
}

_FORMATS: dict[Institution, tuple[type[StatementFormat], ...]] = {
    Institution.REVOLUT: revolut.FORMATS,
}


def _supported(institution: Institution) -> None:
    if institution not in _FORMATS:
        raise UnsupportedInstitutionError(
            institution=str(institution),
            supported=[str(name) for name in _FORMATS],
        )


def products_for(institution: Institution) -> frozenset[str]:
    """The containers this institution exports.

    Asked for when an Account is created, so that the check lives with the
    institution's own vocabulary instead of in a global enum that every new
    bank would have to be added to.
    """
    _supported(institution)
    return _PRODUCTS[institution]


def parse_statement(parsed_csv: ParsedCsv, account: Account) -> ParseOutcome:
    """Read every row of a statement for `account`.

    Raises UnsupportedInstitutionError or UnknownCsvFormatError for the file
    as a whole: an unrecognised header fails once, not once per row.
    """
    _supported(account.institution)
    formats = _FORMATS[account.institution]
    statement_format = next(
        (each for each in formats if each.matches(parsed_csv.header)), None
    )
    if statement_format is None:
        raise UnknownCsvFormatError(
            headers=parsed_csv.header,
            known_formats=[each.ROW_MODEL.__name__ for each in formats],
        )
    logger.debug(
        "csv.format.detected",
        institution=str(account.institution),
        row_format=statement_format.ROW_MODEL.__name__,
        product=str(account.product),
        currency=str(account.currency),
    )
    return parse_rows(statement_format(account), parsed_csv.rows)
