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
    institution: Institution, account: Account, accounts: list[Account]
) -> InstitutionParserBase:
    """Pick the parser for this institution, bound to the target account.

    ``account`` is what the upload is going into - rows are filtered against
    its product and checked against its currency. ``accounts`` is every
    account the user owns, which is what makes a transfer internal.
    """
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
        product=str(account.product),
        currency=str(account.currency),
    )
    return parser_class(account, accounts)
