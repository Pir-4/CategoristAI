"""Reading a whole statement into its chain. Pure: bytes in, no database.

Statement-level rules - which row comes first, how identical rows are kept
apart - live here rather than in a row case, because a single row cannot
show them. The figures of the same files are checked by the golden test;
these two pin what figures alone cannot see.
"""

from app.services.statement_reader import read_statement
from tests.test_data.statement_cases import (
    REPEATED_SAVING,
    TIED_BOOKING,
    TIED_BOOKING_CHAIN,
)


def test_identical_rows_are_numbered_in_file_order():
    golden = REPEATED_SAVING

    statement = read_statement(golden.content, golden.account, golden.accounts)

    assert [item.row.number for item in statement.chain] == [1, 2, 3]
    assert [item.transaction.occurrence for item in statement.chain] == [
        0,
        1,
        2,
    ]


def test_the_chain_follows_booking_and_keeps_a_tie_as_written():
    golden = TIED_BOOKING

    statement = read_statement(golden.content, golden.account, golden.accounts)

    assert [item.row.number for item in statement.chain] == TIED_BOOKING_CHAIN
