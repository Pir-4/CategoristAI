"""Reimbursement settlement. Pure: no session, no queries, no clock.

`settle` is the interface: the transfer amounts and the purchase amounts of one
Reimbursement in, its totals, its remainder, whether it is settled and whether
it may be in this shape out (GLOSSARY: Reimbursement, ADR-0005). Nothing it
derives is stored, as with the Balance: a stored remainder would be a second
copy of the purchases, and every write path would have to keep it in step.

A write path asks about the group as the change would leave it - the proposed
amounts - before it writes anything, so a refusal leaves nothing to undo.
Every path that can move the totals goes through here: adding, editing or
deleting a purchase, adding or removing a transfer, editing a transfer's
amount.

`status_of` is the one rule for a Transaction's Status, because settlement
is half of it: a Transaction is categorised when it carries a Category or
when the Reimbursement it belongs to is settled.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum, auto

from app.core import TransactionStatus

ZERO = Decimal("0.00")


class Refusal(StrEnum):
    """Why a Reimbursement may not be in the shape a change would leave it."""

    NO_TRANSFERS = auto()
    """A Reimbursement never exists without a payment behind it: removing
    its last transfer is refused, and dissolving it is the way out."""

    PURCHASES_EXCEED_TRANSFERS = auto()
    """The purchases would claim money that was never paid back."""


@dataclass(frozen=True, slots=True)
class Settlement:
    """One Reimbursement's sums. Both totals are positive amounts of money."""

    transferred: Decimal
    """What the transfers paid back: an outgoing transfer is negative on the
    statement, so this is the negated sum of their amounts."""

    purchased: Decimal
    """What the purchases listed against it add up to."""

    has_transfers: bool

    @property
    def remainder(self) -> Decimal:
        """What is paid back but not yet accounted for. Negative only in a
        shape that is refused."""
        return self.transferred - self.purchased

    @property
    def refusal(self) -> Refusal | None:
        """Why this shape is not allowed, or None when it is."""
        if not self.has_transfers:
            return Refusal.NO_TRANSFERS
        if self.purchased > self.transferred:
            return Refusal.PURCHASES_EXCEED_TRANSFERS
        return None

    @property
    def settled(self) -> bool:
        """Done: the purchases add up exactly to money that was paid back.
        Until then the difference is uncategorised money.

        Nothing paid back is never settled, even with nothing bought: it
        would file the group's transfers with no purchase behind them. Only
        outgoing transfers belong to a group, so the service refuses that
        shape before it gets here; this keeps the word true on its own.
        """
        return (
            self.refusal is None
            and self.transferred > ZERO
            and self.remainder == ZERO
        )


def settle(
    transfer_amounts: Iterable[Decimal], purchase_amounts: Iterable[Decimal]
) -> Settlement:
    """Read one Reimbursement's amounts, current or proposed.

    `transfer_amounts` are the transfers' amounts as stored, signed as the
    bank writes them; `purchase_amounts` are positive costs.
    """
    transfers = list(transfer_amounts)
    return Settlement(
        transferred=-sum(transfers, ZERO),
        purchased=sum(purchase_amounts, ZERO),
        has_transfers=bool(transfers),
    )


def status_of(*, has_category: bool, settled: bool) -> TransactionStatus:
    """A Transaction's Status (spec: Transaction update contract).

    CATEGORIZED when it carries a Category or its Reimbursement is settled,
    UNCATEGORIZED otherwise; `settled` is False for a Transaction in no
    Reimbursement. Never written by the client, and recomputed in the same
    unit of work as every change to either half. REVIEWED is Phase 5.
    """
    if has_category or settled:
        return TransactionStatus.CATEGORIZED
    return TransactionStatus.UNCATEGORIZED
