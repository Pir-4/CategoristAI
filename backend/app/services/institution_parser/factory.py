"""Which institution reads a statement, and in which of its formats.

`parse_statement` is the whole interface for reading rows: the format is
detected from the header, once per file, and every row goes through it. A
caller never holds a half-configured parser.
"""

import re
from collections.abc import Iterable

import structlog

from app.core.constants import Institution
from app.core.exceptions import (
    InvariantError,
    StatementProductMismatchError,
    UnknownCsvFormatError,
    UnsupportedInstitutionError,
)
from app.models import Account

from . import revolut
from .base import InstitutionSpec, StatementFormat, parse_rows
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


def product_rank(institution: Institution, product: str) -> int:
    """The place of a Product in its bank's own list, the main one first."""
    names = [each.name for each in _spec(institution).products]
    return names.index(product)


def _format(
    institution: Institution, header: list[str]
) -> type[StatementFormat] | None:
    return next(
        (each for each in _spec(institution).formats if each.matches(header)),
        None,
    )


def names_other_end(institution: Institution, columns: Iterable[str]) -> bool:
    """Whether the transfers of a saved statement name their other end, so
    that the Aliases decide which of them are internal.

    `columns` are the keys of any one of its rows' `raw_data`. The archived
    row is asked because nothing else tells: a vault's Account can hold rows
    of both kinds of export, and the owner may have edited the merchant.
    """
    header = list(columns)
    statement_format = _format(institution, header)
    if statement_format is None:
        # The row was read by a known format when it was saved.
        raise InvariantError(
            "A saved row is in no known export format",
            institution=str(institution),
            headers=header,
        )
    return statement_format.NAMES_OTHER_END


def fits_alias_pattern(institution: Institution, text: str) -> bool:
    """Whether a name in this bank's statements is spelled the way it names
    an Account of the owner's own, by the `alias_pattern` of any Product.

    The whole name and a currency the bank's Accounts can be in: looser, and
    anything of two words would pass for a pocket. A name that only contains
    such a spelling, such as Revolut's older `pocket GBP General from GBP`,
    does not fit. The short one in it is the Alias to pick, as it catches
    both; the long one would catch itself alone.
    """
    spec = _spec(institution)
    currencies = "|".join(spec.currencies)
    return any(
        re.fullmatch(
            # The pattern's own text is literal, whatever a bank puts in it.
            re.escape(product.alias_pattern)
            .replace(re.escape("{currency}"), f"(?:{currencies})")
            .replace(re.escape("{name}"), r"\S.*"),
            text,
        )
        for product in spec.products
        if product.alias_pattern is not None
    )


def parse_statement(parsed_csv: ParsedCsv, account: Account) -> ParseOutcome:
    """Read every row of a statement for `account`.

    Raises UnsupportedInstitutionError, UnknownCsvFormatError or
    StatementProductMismatchError for the file as a whole: an unrecognised
    header fails once, not once per row, and so does an export that never
    holds this account's Product.
    """
    statement_format = _format(account.institution, parsed_csv.header)
    if statement_format is None:
        raise UnknownCsvFormatError(
            headers=parsed_csv.header,
            known_formats=[
                each.ROW_MODEL.__name__
                for each in _spec(account.institution).formats
            ],
        )
    logger.debug(
        "csv.format.detected",
        institution=str(account.institution),
        row_format=statement_format.ROW_MODEL.__name__,
        product=str(account.product),
        currency=str(account.currency),
    )
    if account.product not in statement_format.PRODUCTS:
        raise StatementProductMismatchError(
            statement_products=list(statement_format.PRODUCTS),
            account_product=account.product,
        )
    return parse_rows(statement_format(account), parsed_csv.rows)
