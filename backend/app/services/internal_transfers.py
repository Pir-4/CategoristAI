"""When a transfer is internal: the one rule (ADR-0004). Pure.

A statement being read and the transfers already saved are decided by the
same two functions, so an upload and a later change of an Alias can never
disagree.
"""

from collections.abc import Collection, Iterable, Mapping

from app.core import TransactionType


def other_end_names[Key](
    own: Key, aliases: Mapping[Key, Iterable[str]]
) -> frozenset[str]:
    """The names that make a transfer on the Account `own` internal: the
    Aliases of every other Account of the same User.

    `aliases` holds all of the User's Accounts, closed ones included: an old
    statement must read the same way after its other end was closed. The
    Account a row is in is never the other end. Money cannot move from an
    account to itself, so its own Alias in its own row - its owner's name,
    say - is a person.
    """
    return frozenset(
        alias
        for account, names in aliases.items()
        if account != own
        for alias in names
    )


def transfer_type(text: str, names: Collection[str]) -> TransactionType:
    """What a transfer whose text is `text` is, given `other_end_names`.

    Case-sensitive, and by part of the text: an exact match would miss
    `pocket GBP General from GBP`. Whoever legally owns the other Account
    plays no part.
    """
    if any(name in text for name in names):
        return TransactionType.INTERNAL_TRANSFER
    return TransactionType.EXTERNAL_TRANSFER
