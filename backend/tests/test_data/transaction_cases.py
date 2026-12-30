"""Transaction list cases - which types may be filed, and what the
uncategorised queue holds (spec: user stories 17-24, 80-82). Read by
`tests/integration/test_transactions_flow.py`.

`FILEABLE` says, per `TransactionType`, whether it may carry a Category.

`QueueCase` is one Transaction, alone on its Account, of `transaction_type`,
in `bank_state`, in an Upload Batch of `batch_status` (None: in no batch,
which counts as confirmed), made on `start_date`, booked on `completed_date`
(None: when it was made), on an Account filed from `filing_start` (None: from
its beginning); `setup` names what is done to it before the Account's
uncategorised queue is read. The expectation, `queued`, is whether the queue
lists it.

Expected values come from GLOSSARY (Category, Reimbursement) and the spec,
never from the code.
"""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

from app.core import BankState, BatchStatus, TransactionType
from tests.test_data.ledger import SEED_BANK_STATE, SEED_START_DATE

# Which types may carry a Category, from GLOSSARY (Category) and the spec's
# user stories 17-24, not from the code: only money that crosses the edge of
# the tracked Accounts is filed. A new TransactionType fails with a KeyError
# in the tests until somebody decides which side it is on.
FILEABLE: dict[TransactionType, bool] = {
    TransactionType.EXPENSE: True,
    TransactionType.INCOME: True,
    TransactionType.REFUND: True,
    TransactionType.EXTERNAL_TRANSFER: True,
    TransactionType.INTERNAL_TRANSFER: False,
    TransactionType.OPENING_BALANCE: False,
    TransactionType.INTEREST: False,
}

# What is done to the Transaction before the queue is read: filed under a
# Category; marked CATEGORIZED in the database with no Category; put in a
# Reimbursement left with money unaccounted for; or in a settled one.
QueueSetup = Literal["filed", "marked_by_hand", "open_group", "settled_group"]


@dataclass(frozen=True, kw_only=True)
class QueueCase:
    id: str
    transaction_type: TransactionType
    bank_state: BankState = SEED_BANK_STATE
    batch_status: BatchStatus | None = None
    start_date: datetime = SEED_START_DATE
    completed_date: datetime | None = None
    filing_start: date | None = None
    setup: QueueSetup | None = None
    queued: bool


# What the uncategorised queue holds (spec: user stories 80-82): money that
# crosses the edge of the Accounts (FILEABLE), that moved (not REVERTED), with
# no Category, and not a transfer whose Reimbursement is settled. A Draft's
# rows are not in it: the owner files what is confirmed (categories-ui, 47).
# Nor is what was made before the Account's Filing Start (49-55), told by the
# Purchase Day and never by the day of booking.
QUEUE_CASES: list[QueueCase] = [
    *(
        QueueCase(id=f"unfiled_{t}", transaction_type=t, queued=FILEABLE[t])
        for t in TransactionType
    ),
    QueueCase(
        id="filed_is_done",
        transaction_type=TransactionType.EXPENSE,
        setup="filed",
        queued=False,
    ),
    QueueCase(
        # Before the Status followed the Category, a client could write
        # CATEGORIZED over an empty Category; the queue reads the Category.
        id="marked_categorised_by_hand_without_a_category_still_needs_filing",
        transaction_type=TransactionType.EXPENSE,
        setup="marked_by_hand",
        queued=True,
    ),
    QueueCase(
        id="transfer_of_an_unsettled_reimbursement_stays_in_view",
        transaction_type=TransactionType.EXTERNAL_TRANSFER,
        setup="open_group",
        queued=True,
    ),
    QueueCase(
        id="transfer_of_a_settled_reimbursement_is_done",
        transaction_type=TransactionType.EXTERNAL_TRANSFER,
        setup="settled_group",
        queued=False,
    ),
    QueueCase(
        # A reverted Transaction never moved money (GLOSSARY: Bank State):
        # it may still be filed by hand (story 33), but it is not to-do work.
        id="reverted_never_moved_money_and_is_not_to_do",
        transaction_type=TransactionType.EXPENSE,
        bank_state=BankState.REVERTED,
        queued=False,
    ),
    QueueCase(
        # It may still be thrown away with its Draft.
        id="unfiled_in_a_draft_is_not_asked_about_yet",
        transaction_type=TransactionType.EXPENSE,
        batch_status=BatchStatus.DRAFT,
        queued=False,
    ),
    QueueCase(
        id="unfiled_in_a_confirmed_upload_needs_filing",
        transaction_type=TransactionType.EXPENSE,
        batch_status=BatchStatus.CONFIRMED,
        queued=True,
    ),
    QueueCase(
        id="made_before_the_filing_start_and_booked_after_is_not_asked_about",
        transaction_type=TransactionType.EXPENSE,
        start_date=datetime(2026, 12, 31, 23, 59),
        completed_date=datetime(2027, 1, 2, 6, 10),
        filing_start=date(2027, 1, 1),
        queued=False,
    ),
    QueueCase(
        # Midnight is also how a bank that gives no time of day is stored.
        id="made_on_the_filing_start_itself_needs_filing",
        transaction_type=TransactionType.EXPENSE,
        start_date=datetime(2027, 1, 1, 0, 0),
        filing_start=date(2027, 1, 1),
        queued=True,
    ),
]
