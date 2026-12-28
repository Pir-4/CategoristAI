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
from .base import InstitutionSpec, parse_rows
from .rows import ParsedCsv, ParseOutcome

logger = structlog.get_logger(__name__)

_INSTITUTIONS: dict[Institution, InstitutionSpec] = {
    spec.institution: spec for spec in (revolut.SPEC,)
}
"""Every supported bank. A new one is added here and nowhere else."""


def _spec(institution: Institution) -> InstitutionSpec:
    if institution not in _INSTITUTIONS:
        raise UnsupportedInstitutionError(
            institution=str(institution),
            supported=[str(name) for name in _INSTITUTIONS],
        )
    return _INSTITUTIONS[institution]


def supported_institutions() -> list[InstitutionSpec]:
    """Every bank an Account can be created at, with what it offers.

    The same registry `products_for` and `parse_statement` read, so what a
    form offers is what creating an Account accepts and an upload can read.
    """
    return list(_INSTITUTIONS.values())


def products_for(institution: Institution) -> frozenset[str]:
    """The containers this institution exports.

    Asked for when an Account is created, so that the check lives with the
    institution's own vocabulary instead of in a global enum that every new
    bank would have to be added to.
    """
    return frozenset(product.name for product in _spec(institution).products)


def parse_statement(parsed_csv: ParsedCsv, account: Account) -> ParseOutcome:
    """Read every row of a statement for `account`.

    Raises UnsupportedInstitutionError or UnknownCsvFormatError for the file
    as a whole: an unrecognised header fails once, not once per row.
    """
    formats = _spec(account.institution).formats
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
