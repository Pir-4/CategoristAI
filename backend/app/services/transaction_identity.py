"""What makes an upload idempotent: when two rows are the same Transaction.

Two halves of one rule, kept together so they cannot disagree. A statement
numbers its identical-looking rows in file order (`number_occurrences`), and
an upload keeps only the rows whose identity is not stored yet
(`split_duplicates`). Both read the identity from `TRANSACTION_IDENTITY`,
the same tuple the database's unique constraint is built from.

One thing about a payment changes on the bank's side: its name, which may be
a card terminal's own label until the payment is booked. So a pending payment
is also recognised without it (`_renamed`).
"""

from collections import defaultdict
from dataclasses import dataclass
from operator import attrgetter
from uuid import UUID

import structlog
from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import BankState
from app.core.exceptions import DuplicateIdentityInBatchError
from app.models import TRANSACTION_IDENTITY, Transaction
from app.services.bank_updates import is_news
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

_PAYMENT = ("account_id", "start_date", "amount", "fee")
"""What a payment keeps when the bank renames it."""

_payment = attrgetter(*_PAYMENT)
_PAYMENT_COLUMNS = tuple(getattr(Transaction, column) for column in _PAYMENT)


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

    updates: dict[UUID, ParsedTransaction]
    """Rows already stored as pending which this statement moves on, by the
    id of the stored Transaction."""

    duplicates: dict[UUID, ParsedTransaction]
    """Rows already stored that say nothing new, by the id of the stored
    Transaction - in a confirmed batch or in an open Draft alike, so uploading
    one file twice never stacks two copies."""


async def split_duplicates(
    session: AsyncSession, parsed: list[ParsedTransaction]
) -> Split:
    """Separate the rows that are already stored from the ones that are not,
    and of the stored ones those the statement brings news about.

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
        select(
            Transaction.id, Transaction.bank_state, *_IDENTITY_COLUMNS
        ).where(tuple_(*_IDENTITY_COLUMNS).in_(by_identity.keys()))
    )
    stored = {
        tuple(key): (transaction_id, bank_state)
        for transaction_id, bank_state, *key in result.all()
    }
    renamed = await _renamed(
        session,
        {key: item for key, item in by_identity.items() if key not in stored},
        taken={transaction_id for transaction_id, _ in stored.values()},
    )
    stored |= renamed
    split = Split(new=[], updates={}, duplicates={})
    for key, item in by_identity.items():
        if key not in stored:
            split.new.append(item)
            continue
        transaction_id, bank_state = stored[key]
        if is_news(bank_state, item.transaction.bank_state):
            split.updates[transaction_id] = item
        else:
            split.duplicates[transaction_id] = item
    logger.debug(
        "transactions.dedup.checked",
        candidates=len(by_identity),
        existing=len(stored),
        renamed=len(renamed),
        updates=len(split.updates),
    )
    return split


async def _renamed(
    session: AsyncSession,
    missing: dict[tuple, ParsedTransaction],
    taken: set[UUID],
) -> dict[tuple, tuple[UUID, BankState]]:
    """The stored Transactions that rows not found by their identity are
    under another name, with their Bank State, by the identity of the row.

    Only where one of the two is pending: the statement brings the name a
    payment was booked under, or an older file its name from before. Two
    settled rows are two payments. So is a stored one the same file has under
    its own name (`taken`): the bank itself lists it beside this row.
    """
    result = await session.execute(
        select(Transaction.id, Transaction.bank_state, *_PAYMENT_COLUMNS)
        .where(
            tuple_(*_PAYMENT_COLUMNS).in_(
                {_payment(item.transaction) for item in missing.values()}
            ),
            Transaction.id.not_in(taken),
        )
        .order_by(Transaction.occurrence)
    )
    candidates: dict[tuple, list[tuple[UUID, BankState]]] = defaultdict(list)
    for transaction_id, bank_state, *payment in result.all():
        candidates[tuple(payment)].append((transaction_id, bank_state))

    found = {}
    for key, item in missing.items():
        same_payment = candidates[_payment(item.transaction)]
        for candidate in same_payment:
            if BankState.PENDING in (
                candidate[1],
                item.transaction.bank_state,
            ):
                found[key] = candidate
                same_payment.remove(candidate)
                break
    return found
