"""Reimbursement cases - the writes that must run the settlement check, and
the transfers that may join a group (ADR-0005; spec: Testing Decisions,
seam B). Read by `tests/integration/test_reimbursements_flow.py`.

`WritePathCase` is one write made to a settled Reimbursement: transfers of
100.00 and 30.00 (`{top_up}`), purchases of 50.00 (`{purchase}`) and 80.00,
filed under `{category}`, plus a spare outgoing transfer of 5.00 outside it
(`{spare}`); `{rid}` is the group. `url` and `body` name those rows by these
placeholders, which the test fills from the ids it created. The expectation
is the response's status, the `ErrorCode` of a refusal (None when the write
is accepted), and the group as the write leaves it: its transfers' and
purchases' totals, and whether it is settled. Its transfers' Status follows
`settled`.

`EligibilityCase` is one transfer offered to a Reimbursement that holds one
outgoing GBP transfer of 100.00. `candidate` is the factory fields of the
transfer offered, built by `candidate(**overrides)`; `setup` names what is
done to it before it is offered. The expectation is the status and the
`ErrorCode` of a refusal, None when it joins.

`PurchaseCategoryCase` is one Category a purchase cannot take, in a
Reimbursement with one purchase under a Category of mine: `category` names
why it cannot (archived, or another user's) and `path` how the purchase
reaches it (added under it, or edited to it). The expectation is the status
and the `ErrorCode` of the refusal; the purchase keeps its Category.

Expected values are worked out by hand from the amounts above, never copied
from the code.
"""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal

from app.core import (
    BankState,
    BatchStatus,
    Currency,
    ErrorCode,
    TransactionType,
)

# The HTTP methods of the writes that can move a group's totals.
Method = Literal["POST", "PATCH", "DELETE"]


@dataclass(frozen=True, kw_only=True)
class WritePathCase:
    id: str
    method: Method
    url: str
    body: dict[str, Any] | None = None
    status: int
    code: ErrorCode | None = None
    totals: tuple[str, str]
    """(transfers_total, purchases_total) after the write."""
    settled: bool
    """Whether the group is settled after the write."""


# Every write that can move a Reimbursement's totals, from a settled group of
# 130.00 paid and 130.00 bought. A refused change leaves the totals and the
# Status as they were; an allowed one moves the Status with settlement. Each
# case is the only one that goes red when its path skips the check.
WRITE_PATH_CASES: list[WritePathCase] = [
    WritePathCase(
        id="adding_a_purchase_past_the_transfers_is_refused",
        method="POST",
        url="/reimbursements/{rid}/purchases",
        body={"amount": "0.01", "category_id": "{category}"},
        status=409,
        code=ErrorCode.REIMBURSEMENT_PURCHASES_EXCEED_TRANSFERS,
        totals=("130.00", "130.00"),
        settled=True,
    ),
    WritePathCase(
        id="editing_a_purchase_past_the_transfers_is_refused",
        method="PATCH",
        url="/reimbursements/{rid}/purchases/{purchase}",
        body={"amount": "50.01"},
        status=409,
        code=ErrorCode.REIMBURSEMENT_PURCHASES_EXCEED_TRANSFERS,
        totals=("130.00", "130.00"),
        settled=True,
    ),
    WritePathCase(
        id="editing_a_purchase_down_unsettles_the_group",
        method="PATCH",
        url="/reimbursements/{rid}/purchases/{purchase}",
        body={"amount": "49.99"},
        status=200,
        totals=("130.00", "129.99"),
        settled=False,
    ),
    WritePathCase(
        id="deleting_a_purchase_unsettles_the_group",
        method="DELETE",
        url="/reimbursements/{rid}/purchases/{purchase}",
        status=200,
        totals=("130.00", "80.00"),
        settled=False,
    ),
    WritePathCase(
        id="adding_a_transfer_unsettles_the_group",
        method="POST",
        url="/reimbursements/{rid}/transfers",
        body={"transaction_id": "{spare}"},
        status=200,
        totals=("135.00", "130.00"),
        settled=False,
    ),
    WritePathCase(
        id="removing_a_transfer_below_the_purchases_is_refused",
        method="DELETE",
        url="/reimbursements/{rid}/transfers/{top_up}",
        status=409,
        code=ErrorCode.REIMBURSEMENT_PURCHASES_EXCEED_TRANSFERS,
        totals=("130.00", "130.00"),
        settled=True,
    ),
    WritePathCase(
        id="editing_a_transfer_amount_below_the_purchases_is_refused",
        method="PATCH",
        url="/transactions/{top_up}",
        body={"amount": "-29.99"},
        status=409,
        code=ErrorCode.REIMBURSEMENT_PURCHASES_EXCEED_TRANSFERS,
        totals=("130.00", "130.00"),
        settled=True,
    ),
    WritePathCase(
        # Regression: only the settlement check ran on this edit, so a
        # transfer could stop being outgoing. Zero is the boundary; a sign
        # flipped to incoming is refused by the same rule, as on joining.
        id="editing_a_transfer_amount_to_not_outgoing_is_refused",
        method="PATCH",
        url="/transactions/{top_up}",
        body={"amount": "0.00"},
        status=422,
        code=ErrorCode.REIMBURSEMENT_TRANSFER_WRONG_KIND,
        totals=("130.00", "130.00"),
        settled=True,
    ),
    WritePathCase(
        id="editing_a_transfer_amount_up_unsettles_the_group",
        method="PATCH",
        url="/transactions/{top_up}",
        body={"amount": "-30.01"},
        status=200,
        totals=("130.01", "130.00"),
        settled=False,
    ),
    WritePathCase(
        # The transfer and its purchases would both count (ADR-0005).
        id="filing_a_grouped_transfer_directly_is_refused",
        method="PATCH",
        url="/transactions/{top_up}",
        body={"category_id": "{category}"},
        status=409,
        code=ErrorCode.TRANSACTION_IN_REIMBURSEMENT,
        totals=("130.00", "130.00"),
        settled=True,
    ),
    WritePathCase(
        # Regression of the rule "Status follows the Category" alone: a
        # grouped transfer holds no Category, yet a settled one is filed.
        id="clearing_a_grouped_transfers_category_keeps_it_categorised",
        method="PATCH",
        url="/transactions/{top_up}",
        body={"category_id": None},
        status=200,
        totals=("130.00", "130.00"),
        settled=True,
    ),
]


def candidate(**overrides: Any) -> dict[str, Any]:
    """The factory fields of a transfer offered to a group: an outgoing
    external transfer of 30.00 on a GBP Account, in no Upload Batch (which
    counts as confirmed). A case passes only what differs."""
    return {
        "amount": Decimal("-30.00"),
        "transaction_type": TransactionType.EXTERNAL_TRANSFER,
        **overrides,
    }


# What is done to the candidate before it is offered: put in another of my
# groups, filed under one of my Categories, or created for another user.
Setup = Literal["grouped", "filed", "foreign"]


@dataclass(frozen=True, kw_only=True)
class EligibilityCase:
    id: str
    candidate: dict[str, Any] = field(default_factory=candidate)
    setup: Setup | None = None
    status: int
    code: ErrorCode | None = None


# Which transfers may join a Reimbursement (spec stories 68-73, 76, 78): only
# the owner's outgoing external transfers, confirmed, not reverted, not filed,
# in no other group and in the group's currency. Each refusal has its code:
# 422 for the wrong kind of Transaction, 409 for a state that can change.
ELIGIBILITY_CASES: list[EligibilityCase] = [
    EligibilityCase(
        id="income_is_the_wrong_kind",
        candidate=candidate(
            amount=Decimal("40.00"), transaction_type=TransactionType.INCOME
        ),
        status=422,
        code=ErrorCode.REIMBURSEMENT_TRANSFER_WRONG_KIND,
    ),
    EligibilityCase(
        id="an_incoming_transfer_is_the_wrong_kind",
        candidate=candidate(amount=Decimal("40.00")),
        status=422,
        code=ErrorCode.REIMBURSEMENT_TRANSFER_WRONG_KIND,
    ),
    EligibilityCase(
        id="an_internal_transfer_is_the_wrong_kind",
        candidate=candidate(transaction_type=TransactionType.INTERNAL_TRANSFER),
        status=422,
        code=ErrorCode.REIMBURSEMENT_TRANSFER_WRONG_KIND,
    ),
    EligibilityCase(
        id="a_transfer_in_a_draft_is_refused",
        candidate=candidate(batch_status=BatchStatus.DRAFT),
        status=409,
        code=ErrorCode.REIMBURSEMENT_TRANSFER_NOT_CONFIRMED,
    ),
    EligibilityCase(
        id="a_reverted_transfer_is_refused",
        candidate=candidate(bank_state=BankState.REVERTED),
        status=409,
        code=ErrorCode.REIMBURSEMENT_TRANSFER_REVERTED,
    ),
    EligibilityCase(
        id="a_transfer_in_another_reimbursement_is_refused",
        setup="grouped",
        status=409,
        code=ErrorCode.REIMBURSEMENT_TRANSFER_ALREADY_GROUPED,
    ),
    EligibilityCase(
        id="a_transfer_filed_under_a_category_is_refused",
        setup="filed",
        status=409,
        code=ErrorCode.REIMBURSEMENT_TRANSFER_ALREADY_FILED,
    ),
    EligibilityCase(
        id="a_transfer_in_another_currency_is_refused",
        candidate=candidate(currency=Currency.EUR),
        status=409,
        code=ErrorCode.REIMBURSEMENT_CURRENCY_MISMATCH,
    ),
    EligibilityCase(
        # Answers exactly as a transfer that does not exist.
        id="another_users_transfer_reads_as_missing",
        setup="foreign",
        status=422,
        code=ErrorCode.REIMBURSEMENT_TRANSFER_NOT_FOUND,
    ),
    EligibilityCase(
        # The control: an upload, once confirmed, is history.
        id="a_transfer_from_a_confirmed_upload_joins",
        candidate=candidate(batch_status=BatchStatus.CONFIRMED),
        status=200,
    ),
]


# Why a Category cannot be used, and how a purchase would reach it.
UnusableCategory = Literal["archived", "foreign"]
PurchasePath = Literal["add", "edit"]


@dataclass(frozen=True, kw_only=True)
class PurchaseCategoryCase:
    id: str
    path: PurchasePath
    category: UnusableCategory
    status: int
    code: ErrorCode


# A purchase takes only a Category the owner can use, as a Transaction does
# (spec story 77): mine and not archived, refused with the code a
# Transaction would get. Somebody else's reads as missing.
PURCHASE_CATEGORY_CASES: list[PurchaseCategoryCase] = [
    PurchaseCategoryCase(
        id="adding_under_an_archived_category",
        path="add",
        category="archived",
        status=422,
        code=ErrorCode.CATEGORY_ARCHIVED,
    ),
    PurchaseCategoryCase(
        id="adding_under_another_users_category",
        path="add",
        category="foreign",
        status=422,
        code=ErrorCode.TRANSACTION_CATEGORY_NOT_FOUND,
    ),
    PurchaseCategoryCase(
        id="moving_to_another_users_category",
        path="edit",
        category="foreign",
        status=422,
        code=ErrorCode.TRANSACTION_CATEGORY_NOT_FOUND,
    ),
]
