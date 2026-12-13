"""Reading a whole statement into its chain. Pure: bytes in, no database.

Statement-level rules - which row comes first, how identical rows are kept
apart - live here rather than in a row case, because a single row cannot
show them.
"""

from app.services.statement_reader import read_statement
from tests.test_data.statement_cases import (
    REPEATED_SAVING_STATEMENT,
    TIED_BOOKING_CHAIN,
    TIED_BOOKING_STATEMENT,
    statement_account,
)


def test_identical_rows_are_numbered_in_file_order():
    account = statement_account()

    statement = read_statement(REPEATED_SAVING_STATEMENT, account, [account])

    assert [item.row.number for item in statement.chain] == [1, 2, 3]
    assert [item.transaction.occurrence for item in statement.chain] == [
        0,
        1,
        2,
    ]


def test_the_chain_follows_booking_and_keeps_a_tie_as_written():
    account = statement_account()

    statement = read_statement(TIED_BOOKING_STATEMENT, account, [account])

    assert [item.row.number for item in statement.chain] == TIED_BOOKING_CHAIN
