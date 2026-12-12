import structlog

from app.core.constants import Institution
from app.core.exceptions import UnsupportedInstitutionError
from app.models import Account

from .base import InstitutionParserBase
from .revolut import RevolutParser

logger = structlog.get_logger(__name__)

PARSER_MAP = {
    Institution.REVOLUT: RevolutParser,
}


def products_for(institution: Institution) -> frozenset[str]:
    """The containers this institution exports.

    Asked for when an Account is created, so that the check lives with the
    institution's own vocabulary instead of in a global enum that every new
    bank would have to be added to.
    """
    parser_class = PARSER_MAP.get(institution)
    if parser_class is None:
        raise UnsupportedInstitutionError(
            institution=str(institution),
            supported=[str(name) for name in PARSER_MAP],
        )
    return parser_class.PRODUCTS


def get_parser(
    institution: Institution, accounts: list[Account]
) -> InstitutionParserBase:
    parser_class = PARSER_MAP.get(institution)
    if parser_class is None:
        raise UnsupportedInstitutionError(
            institution=str(institution),
            supported=[str(name) for name in PARSER_MAP],
        )
    logger.debug(
        "parser.selected",
        institution=str(institution),
        parser=parser_class.__name__,
    )
    return parser_class(accounts)
