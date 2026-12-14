"""What makes an upload idempotent: when two rows are the same Transaction.

Two halves of one rule, kept together so they cannot disagree. A statement
numbers its identical-looking rows in file order (`number_occurrences`), and
an upload keeps only the rows whose identity is not stored yet
(`split_duplicates`). Both read the identity from `TRANSACTION_IDENTITY`,
the same tuple the database's unique constraint is built from.
"""

from collections import defaultdict
from dataclasses import dataclass
from operator import attrgetter

import structlog
from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import DuplicateIdentityInBatchError
from app.models import TRANSACTION_IDENTITY, Transaction
from app.services.institution_parser import ParsedTransaction

logger = structlog.get_logger(__name__)

_identity = attrgetter(*TRANSACTION_IDENTITY)
"""The full identity of a Transaction, occurrence included."""

_lookalike = attrgetter(
    *(column for column in TRANSACTION_IDENTITY if column != "occurrence")
)
"""Everything but the occurrence: what makes rows look identical."""

_IDENTITY_COLUMNS = tuple(
    getattr(Transaction, column) for column in TRANSACTION_IDENTITY
)


def number_occurrences(parsed: list[ParsedTransaction]) -> None:
    """Number identical-looking rows 0, 1, 2... in the order given.

    Bank exports carry no time of day for some products, so a statement can
    legitimately hold the same date, merchant and amount twice. The counter
    keeps those rows apart, and it stays stable on re-upload only because it
    is assigned in file order - so call this before anything sorts the rows.
    Every Transaction must already carry its `account_id`.
    """
    seen: dict[tuple, int] = defaultdict(int)
    for item in parsed:
        transaction = item.transaction
        key = _lookalike(transaction)
        transaction.occurrence = seen[key]
        seen[key] += 1
        if transaction.occurrence:
            logger.debug(
                "csv.row.repeated",
                row_number=item.row.number,
                occurrence=transaction.occurrence,
            )


@dataclass(frozen=True, slots=True)
class Split:
    new: list[ParsedTransaction]
    """Rows not stored yet, in the order given."""

    duplicates: list[ParsedTransaction]
    """Rows whose identity is already stored - in a confirmed batch or in an
    open Draft alike, so uploading one file twice never stacks two copies."""


async def split_duplicates(
    session: AsyncSession, parsed: list[ParsedTransaction]
) -> Split:
    """Separate the rows that are already stored from the ones that are not.

    Two rows of one upload sharing an identity is impossible once occurrences
    are numbered; if it happens the numbering is broken, not the user's file,
    and it raises rather than quietly keeping one of them.
    """
    by_identity: dict[tuple, ParsedTransaction] = {}
    for item in parsed:
        key = _identity(item.transaction)
        existing = by_identity.get(key)
        if existing is not None:
            raise DuplicateIdentityInBatchError(
                row_a=existing.row.number, row_b=item.row.number
            )
        by_identity[key] = item

    result = await session.execute(
        select(*_IDENTITY_COLUMNS).where(
            tuple_(*_IDENTITY_COLUMNS).in_(by_identity.keys())
        )
    )
    stored = {tuple(row) for row in result.all()}
    logger.debug(
        "transactions.dedup.checked",
        candidates=len(by_identity),
        existing=len(stored),
    )
    return Split(
        new=[item for key, item in by_identity.items() if key not in stored],
        duplicates=[item for key, item in by_identity.items() if key in stored],
    )
