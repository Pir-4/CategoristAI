"""Whole statements read the way the bank wrote them. Pure: no database.

Each golden file goes through `read_statement` - the seam an upload reads a
file through - and then through the balance calculator, and the result is
compared with the file's `expected.toml`. The expectations come from the
statement itself (its Balance column, its rows), so this is the app checked
against the bank, not against an earlier run of itself.

The household is shaped like the owner's real exports, linked across four
statements; the scenarios each pin one rule a regeneration must never drop.
See `tests/test_data/golden.py` for the layout.
"""

from collections import Counter

import pytest

from app.core.exceptions import UploadError
from app.services.balance_calculator import (
    compute_balance,
    find_first_divergence,
    last_reported_balance,
)
from app.services.statement_reader import Statement, read_statement
from tests.test_data.golden import Divergence, GoldenFile, Reading, golden_files

GOLDEN = golden_files()


def _reading(statement: Statement) -> Reading:
    chain = statement.chain
    transactions = [item.transaction for item in chain]
    figures = compute_balance(transactions)
    broken = find_first_divergence(transactions)
    return Reading(
        total=statement.total_rows,
        parsed=len(statement.parsed),
        foreign_product=len(statement.foreign_product),
        skipped=len(statement.skipped),
        failed=len(statement.failed),
        booked=figures.booked,
        available=figures.available,
        reported_booked=last_reported_balance(transactions),
        booked_through=figures.booked_through,
        divergence=(
            None
            if broken is None
            else Divergence(
                row=next(
                    item.row.number
                    for item in chain
                    if item.transaction is broken.transaction
                ),
                difference=broken.difference,
            )
        ),
        types=dict(Counter(t.transaction_type for t in transactions)),
    )


@pytest.mark.parametrize("golden", GOLDEN, ids=[g.id for g in GOLDEN])
def test_a_golden_statement_reads_as_the_bank_wrote_it(golden: GoldenFile):
    if golden.error is not None:
        with pytest.raises(UploadError) as raised:
            read_statement(golden.content, golden.account, golden.accounts)
        assert raised.value.code == golden.error
        return

    statement = read_statement(golden.content, golden.account, golden.accounts)

    assert _reading(statement) == golden.expected
