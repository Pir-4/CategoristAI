"""The balance rules. Pure arithmetic, so no database and no mocks.

Every case is defined once in `tests/test_data/balance_cases.py` and read
here; the names are the specification of what the calculator guarantees.
"""

import pytest

from app.core import BankState
from app.services.balance_calculator import read_chain
from tests.test_data.balance_cases import (
    BALANCE_CASES,
    CHAIN_ORDER_CASES,
    DIVERGENCE_CASES,
    BalanceCase,
    ChainOrderCase,
    DivergenceCase,
    tr,
)


@pytest.mark.parametrize(
    "case", BALANCE_CASES, ids=[case.id for case in BALANCE_CASES]
)
def test_balance(case: BalanceCase):
    reading = read_chain(case.transactions, as_of=case.as_of)
    figures = reading.figures

    assert figures.booked == case.booked
    assert figures.available == case.available
    assert figures.computed_through == case.computed_through
    # Not the same question: a pending row advances the figures' date but
    # has been checked against nothing, so it may not advance this one.
    assert figures.booked_through == case.booked_through
    assert reading.reported_booked == case.reported_booked


@pytest.mark.parametrize(
    "case", DIVERGENCE_CASES, ids=[case.id for case in DIVERGENCE_CASES]
)
def test_divergence(case: DivergenceCase):
    found = read_chain(case.transactions).divergence

    if case.diverges_at is None:
        assert found is None, (
            f"expected the chain to close, diverged at {found}"
        )
        return

    assert found is not None
    # The owner has to be able to point at the row, so identity matters, not
    # just the fact that something is off somewhere.
    assert found.transaction is case.transactions[case.diverges_at]
    assert found.difference == case.difference


@pytest.mark.parametrize(
    "case", CHAIN_ORDER_CASES, ids=[case.id for case in CHAIN_ORDER_CASES]
)
def test_chain_order(case: ChainOrderCase):
    chain = read_chain(case.links).chain

    assert [link.merchant for link in chain] == case.chain


def test_the_reported_balance_is_the_end_of_the_chain():
    """A statement is a sequence: its final figure is what it asserts.

    Not the largest, and not the latest date - the chain's last link.
    """
    reading = read_chain(
        [
            tr("100.00", reported="100.00"),
            tr("-10.00", reported="90.00"),
            # Pending: the bank prints no figure beside it to end on.
            tr("-1.75", state=BankState.PENDING, reported=None),
        ]
    )

    assert reading.reported_booked == 90
    assert reading.booked_difference == 0


def test_without_a_reported_balance_there_is_no_difference():
    """The savings format supplies no figure, so there is nothing to compare
    against - which is not the same as agreeing."""
    reading = read_chain([tr("-1.75", reported=None)])

    assert reading.reported_booked is None
    assert reading.booked_difference is None
