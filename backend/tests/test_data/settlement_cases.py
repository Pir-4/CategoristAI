"""Settlement cases - the single source of truth for a Reimbursement's sums.

A Reimbursement is settled when its purchases add up exactly to its transfers,
and purchases may never add up to more (GLOSSARY: Reimbursement, ADR-0005).
Each case is one group of amounts, current or proposed by a change, and what
the computation must say about it. Expected values are worked out by hand from
the amounts, never copied from the code.

Transfer amounts are written as the bank writes them: an outgoing transfer is
negative. Purchase amounts are positive costs, as the owner enters them.
"""

from dataclasses import dataclass
from decimal import Decimal

from app.services.settlement import Refusal


@dataclass(frozen=True)
class SettlementCase:
    id: str
    transfers: list[str]
    purchases: list[str]
    remainder: Decimal
    settled: bool
    refusal: Refusal | None = None


# What a group of amounts reads as, and whether a change that leads to it is
# allowed. The five shapes the spec names (Testing Decisions, seam C), and
# one regression.
SETTLEMENT_CASES: list[SettlementCase] = [
    SettlementCase(
        # The case that prompted the design: the first transfer fell short and
        # a second one made up the difference.
        id="two_transfers_covering_the_purchases_exactly_are_settled",
        transfers=["-100.00", "-30.00"],
        purchases=["50.00", "80.00"],
        remainder=Decimal("0.00"),
        settled=True,
    ),
    SettlementCase(
        id="a_remainder_left_is_not_settled_and_still_allowed",
        transfers=["-100.00"],
        purchases=["60.00"],
        remainder=Decimal("40.00"),
        settled=False,
    ),
    SettlementCase(
        id="purchases_over_the_transfers_by_a_penny_are_refused",
        transfers=["-100.00"],
        purchases=["60.00", "40.01"],
        remainder=Decimal("-0.01"),
        settled=False,
        refusal=Refusal.PURCHASES_EXCEED_TRANSFERS,
    ),
    SettlementCase(
        # No purchases either, so this is its own rule and not the one above:
        # a Reimbursement never exists without a payment behind it.
        id="removing_the_last_transfer_is_refused",
        transfers=[],
        purchases=[],
        remainder=Decimal("0.00"),
        settled=False,
        refusal=Refusal.NO_TRANSFERS,
    ),
    SettlementCase(
        # A transfer of 100.00 corrected to 70.00 through PATCH /transactions
        # while 80.00 of purchases are listed against it.
        id="a_transfer_edited_below_the_purchases_is_refused",
        transfers=["-70.00"],
        purchases=["80.00"],
        remainder=Decimal("-10.00"),
        settled=False,
        refusal=Refusal.PURCHASES_EXCEED_TRANSFERS,
    ),
    SettlementCase(
        # Regression: a transfer edited to +100.00 beside one of -100.00
        # left nothing paid back and nothing bought, and that read as
        # settled, filing both transfers with no purchase behind them. The
        # service now refuses the edit; this keeps the word honest too.
        id="a_group_that_paid_nothing_back_is_not_settled",
        transfers=["-100.00", "100.00"],
        purchases=[],
        remainder=Decimal("0.00"),
        settled=False,
    ),
]
