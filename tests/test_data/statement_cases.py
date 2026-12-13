"""Whole statements for the statement-reading seam, as the bank's CSV files.

Files rather than rows built in Python: what `read_statement` takes is bytes,
and a file on disk is the closest thing to the export it imitates. They are
read, never written, by the tests. Values are invented; the shapes are the
owner's.
"""

from pathlib import Path

from app.core import Currency, Institution
from app.models import Account

STATEMENT_DIR = Path(__file__).resolve().parent / "statement_reader"


def statement_account() -> Account:
    """The account a statement is read into. Real and unsaved: the seam needs
    no database, so a stub would only be a second thing to keep in step."""
    return Account(
        name="auto_test_statement",
        institution=Institution.REVOLUT,
        institution_acc_name="auto_test_statement",
        product="Current",
        currency=Currency.GBP,
    )


# Savings exports carry no time of day, so the same date, description and
# amount can genuinely repeat - real data has groups up to three deep. Only
# the occurrence counter keeps such rows apart in the identity key.
REPEATED_SAVING_STATEMENT = (STATEMENT_DIR / "repeated_saving.csv").read_bytes()


# A week in the order the bank exports it, which is not the order it booked
# it in. Row 1 was started first but booked last, so it ends the chain. Rows
# 3 and 4 were booked in the same second and row 4 was *started* earlier -
# the joint statement's shape, where breaking the tie by start date swapped
# the pair and the divergence report named a row with nothing wrong with it.
# The Balance column closes along the chain order below and nowhere else.
TIED_BOOKING_STATEMENT = (STATEMENT_DIR / "tied_booking.csv").read_bytes()
TIED_BOOKING_CHAIN = [2, 3, 4, 1]
"""Row numbers of TIED_BOOKING_STATEMENT, in the order the bank booked them."""
