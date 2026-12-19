"""The settlement rules. Pure arithmetic, so no database and no mocks.

Every case is defined once in `tests/test_data/settlement_cases.py`; the ids
are the specification of when a Reimbursement is settled and which changes it
refuses.
"""

from decimal import Decimal

import pytest

from app.services.settlement import settle
from tests.test_data.settlement_cases import SETTLEMENT_CASES, SettlementCase


@pytest.mark.parametrize(
    "case", SETTLEMENT_CASES, ids=[case.id for case in SETTLEMENT_CASES]
)
def test_settlement(case: SettlementCase):
    settlement = settle(
        [Decimal(amount) for amount in case.transfers],
        [Decimal(amount) for amount in case.purchases],
    )

    assert settlement.remainder == case.remainder
    assert settlement.settled is case.settled
    assert settlement.refusal is case.refusal
