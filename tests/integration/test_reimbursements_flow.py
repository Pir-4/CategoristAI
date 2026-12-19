"""The /reimbursements endpoints end to end: grouping transfers, listing the
purchases they paid for, settlement, and the transfers' Status following it.

Transfers and Categories are seeded through the models (see the factories in
conftest): the only API path to a Transaction is a CSV upload. Every write
that can move a Reimbursement's totals must run the settlement check, so the
write-path table below holds one case per path; breaking the call on a path
turns exactly its case red. Failures are pinned by their `code`.
"""

from decimal import Decimal
from uuid import UUID

import pytest
from httpx import AsyncClient

from app.core import (
    BankState,
    BatchStatus,
    Currency,
    ErrorCode,
    TransactionStatus,
    TransactionType,
)
from tests.helpers import RegisteredUser

pytestmark = pytest.mark.asyncio(loop_scope="session")

TRANSFER = TransactionType.EXTERNAL_TRANSFER


async def _outgoing(transaction_factory, user: RegisteredUser, amount: str):
    """One of the user's outgoing external transfers, in GBP, confirmed."""
    return await transaction_factory(
        user.user_id, amount=Decimal(amount), transaction_type=TRANSFER
    )


async def _create(
    client: AsyncClient, user: RegisteredUser, *transfer_ids: UUID
) -> dict:
    response = await client.post(
        "/reimbursements",
        json={"transfer_ids": [str(t) for t in transfer_ids]},
        headers=user.headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _add_purchase(
    client: AsyncClient,
    user: RegisteredUser,
    reimbursement_id: str,
    amount: str,
    category_id: UUID,
):
    return await client.post(
        f"/reimbursements/{reimbursement_id}/purchases",
        json={"amount": amount, "category_id": str(category_id)},
        headers=user.headers,
    )


def _statuses(reimbursement: dict) -> set[str]:
    return {transfer["status"] for transfer in reimbursement["transfers"]}


async def test_a_second_transfer_makes_up_the_difference_and_settles_the_group(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """The case the design exists for (ADR-0005): a transfer of 100.00 fell
    short of 130.00 of purchases, and a second one of 30.00 made up the
    difference. Purchases are refused while they would exceed the transfers;
    once they add up exactly the group is settled and its transfers count as
    categorised, in the list of Transactions too.
    """
    # 1. Given two of my outgoing transfers and two Categories.
    user: RegisteredUser = await register_user()
    first = await _outgoing(transaction_factory, user, "-100.00")
    top_up = await _outgoing(transaction_factory, user, "-30.00")
    groceries = await category_factory(user.user_id)
    pharmacy = await category_factory(user.user_id)

    # 2. When a Reimbursement is made from the first and a purchase listed,
    #    then 50.00 of the 100.00 is still unaccounted for.
    created = await _create(client, user, first.id)
    rid = created["id"]
    listed = await _add_purchase(client, user, rid, "50.00", groceries.id)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert (body["transfers_total"], body["purchases_total"]) == (
        "100.00",
        "50.00",
    )
    assert (body["remainder"], body["settled"]) == ("50.00", False)
    assert _statuses(body) == {TransactionStatus.UNCATEGORIZED}

    # 3. When the second purchase would take the total past the transfers,
    #    then it is refused.
    over = await _add_purchase(client, user, rid, "80.00", pharmacy.id)
    assert over.status_code == 409, over.text
    assert (
        over.json()["code"]
        == ErrorCode.REIMBURSEMENT_PURCHASES_EXCEED_TRANSFERS
    )

    # 4. When the top-up joins the group, the same purchase fits exactly and
    #    the group is settled, with both transfers categorised.
    joined = await client.post(
        f"/reimbursements/{rid}/transfers",
        json={"transaction_id": str(top_up.id)},
        headers=user.headers,
    )
    assert joined.status_code == 200, joined.text
    settled = await _add_purchase(client, user, rid, "80.00", pharmacy.id)
    assert settled.status_code == 200, settled.text
    body = settled.json()
    assert (body["transfers_total"], body["purchases_total"]) == (
        "130.00",
        "130.00",
    )
    assert (body["remainder"], body["settled"]) == ("0.00", True)
    assert _statuses(body) == {TransactionStatus.CATEGORIZED}

    # 5. And the Transaction list says the same, and the settled filter
    #    finds the group.
    transactions = await client.get("/transactions", headers=user.headers)
    status = {row["id"]: row["status"] for row in transactions.json()}
    assert status[str(first.id)] == TransactionStatus.CATEGORIZED
    assert status[str(top_up.id)] == TransactionStatus.CATEGORIZED
    done = await client.get(
        "/reimbursements", params={"settled": True}, headers=user.headers
    )
    open_ = await client.get(
        "/reimbursements", params={"settled": False}, headers=user.headers
    )
    assert [r["id"] for r in done.json()] == [rid]
    assert open_.json() == []


async def _settled_group(
    client: AsyncClient,
    user: RegisteredUser,
    category_factory,
    transaction_factory,
) -> dict[str, str]:
    """A settled Reimbursement: transfers of 100.00 and 30.00, purchases of
    50.00 and 80.00. Returns the ids a write-path case names."""
    first = await _outgoing(transaction_factory, user, "-100.00")
    top_up = await _outgoing(transaction_factory, user, "-30.00")
    spare = await _outgoing(transaction_factory, user, "-5.00")
    category = await category_factory(user.user_id)
    created = await _create(client, user, first.id, top_up.id)
    rid = created["id"]
    for amount in ("50.00", "80.00"):
        response = await _add_purchase(client, user, rid, amount, category.id)
        assert response.status_code == 200, response.text
    body = response.json()
    assert body["settled"] is True
    small = next(p for p in body["purchases"] if p["amount"] == "50.00")
    return {
        "rid": rid,
        "top_up": str(top_up.id),
        "spare": str(spare.id),
        "purchase": small["id"],
        "category": str(category.id),
    }


# Every write that can move a Reimbursement's totals, from a settled group of
# 130.00 paid and 130.00 bought. A refused change leaves the totals and the
# Status as they were; an allowed one moves the Status with settlement. Each
# case is the only one that goes red when its path skips the check.
WRITE_PATHS = [
    # (id, method, url, body, status, code, totals after, settled after)
    (
        "adding_a_purchase_past_the_transfers_is_refused",
        "POST",
        "/reimbursements/{rid}/purchases",
        {"amount": "0.01", "category_id": "{category}"},
        409,
        ErrorCode.REIMBURSEMENT_PURCHASES_EXCEED_TRANSFERS,
        ("130.00", "130.00"),
        True,
    ),
    (
        "editing_a_purchase_past_the_transfers_is_refused",
        "PATCH",
        "/reimbursements/{rid}/purchases/{purchase}",
        {"amount": "50.01"},
        409,
        ErrorCode.REIMBURSEMENT_PURCHASES_EXCEED_TRANSFERS,
        ("130.00", "130.00"),
        True,
    ),
    (
        "editing_a_purchase_down_unsettles_the_group",
        "PATCH",
        "/reimbursements/{rid}/purchases/{purchase}",
        {"amount": "49.99"},
        200,
        None,
        ("130.00", "129.99"),
        False,
    ),
    (
        "deleting_a_purchase_unsettles_the_group",
        "DELETE",
        "/reimbursements/{rid}/purchases/{purchase}",
        None,
        200,
        None,
        ("130.00", "80.00"),
        False,
    ),
    (
        "adding_a_transfer_unsettles_the_group",
        "POST",
        "/reimbursements/{rid}/transfers",
        {"transaction_id": "{spare}"},
        200,
        None,
        ("135.00", "130.00"),
        False,
    ),
    (
        "removing_a_transfer_below_the_purchases_is_refused",
        "DELETE",
        "/reimbursements/{rid}/transfers/{top_up}",
        None,
        409,
        ErrorCode.REIMBURSEMENT_PURCHASES_EXCEED_TRANSFERS,
        ("130.00", "130.00"),
        True,
    ),
    (
        "editing_a_transfer_amount_below_the_purchases_is_refused",
        "PATCH",
        "/transactions/{top_up}",
        {"amount": "-29.99"},
        409,
        ErrorCode.REIMBURSEMENT_PURCHASES_EXCEED_TRANSFERS,
        ("130.00", "130.00"),
        True,
    ),
    (
        "editing_a_transfer_amount_up_unsettles_the_group",
        "PATCH",
        "/transactions/{top_up}",
        {"amount": "-30.01"},
        200,
        None,
        ("130.01", "130.00"),
        False,
    ),
    (
        # The transfer and its purchases would both count (ADR-0005).
        "filing_a_grouped_transfer_directly_is_refused",
        "PATCH",
        "/transactions/{top_up}",
        {"category_id": "{category}"},
        409,
        ErrorCode.TRANSACTION_IN_REIMBURSEMENT,
        ("130.00", "130.00"),
        True,
    ),
    (
        # Regression of the rule "Status follows the Category" alone: a
        # grouped transfer holds no Category, yet a settled one is filed.
        "clearing_a_grouped_transfers_category_keeps_it_categorised",
        "PATCH",
        "/transactions/{top_up}",
        {"category_id": None},
        200,
        None,
        ("130.00", "130.00"),
        True,
    ),
]


def _fill(value, ids: dict[str, str]):
    if isinstance(value, str):
        return value.format(**ids)
    if isinstance(value, dict):
        return {key: _fill(item, ids) for key, item in value.items()}
    return value


@pytest.mark.parametrize(
    ("label", "method", "url", "body", "status", "code", "totals", "settled"),
    WRITE_PATHS,
    ids=[case[0] for case in WRITE_PATHS],
)
async def test_every_write_that_moves_the_totals_runs_the_settlement_check(
    client: AsyncClient,
    register_user,
    category_factory,
    transaction_factory,
    label: str,
    method: str,
    url: str,
    body: dict | None,
    status: int,
    code: ErrorCode | None,
    totals: tuple[str, str],
    settled: bool,
):
    """Purchases never add up to more than the transfers, however the
    numbers change, and the transfers' Status follows settlement in the same
    unit of work as the change that moved it (ADR-0005, spec stories 46, 59,
    62-64, 74, 75).
    """
    # Given a settled Reimbursement.
    user: RegisteredUser = await register_user()
    ids = await _settled_group(
        client, user, category_factory, transaction_factory
    )

    # When one write is made to it.
    response = await client.request(
        method,
        _fill(url, ids),
        json=_fill(body, ids),
        headers=user.headers,
    )

    # Then it is refused with its code, or accepted.
    assert response.status_code == status, f"{label}: {response.text}"
    if code is not None:
        assert response.json()["code"] == code

    # And the group reads as the change left it, its Status with it.
    after = await client.get(
        f"/reimbursements/{ids['rid']}", headers=user.headers
    )
    group = after.json()
    assert (group["transfers_total"], group["purchases_total"]) == totals
    assert group["settled"] is settled
    expected = (
        TransactionStatus.CATEGORIZED
        if settled
        else TransactionStatus.UNCATEGORIZED
    )
    assert _statuses(group) == {expected}


# Which transfers may join a Reimbursement (spec stories 68-73, 76, 78): only
# the owner's outgoing external transfers, confirmed, not reverted, not filed,
# in no other group and in the group's currency. Each refusal has its code:
# 422 for the wrong kind of Transaction, 409 for a state that can change.
# `setup` names what is done to the candidate before it is offered.
ELIGIBILITY = [
    # (id, factory overrides, setup, status, code)
    (
        "income_is_the_wrong_kind",
        {"amount": "40.00", "transaction_type": TransactionType.INCOME},
        None,
        422,
        ErrorCode.REIMBURSEMENT_TRANSFER_WRONG_KIND,
    ),
    (
        "an_incoming_transfer_is_the_wrong_kind",
        {"amount": "40.00"},
        None,
        422,
        ErrorCode.REIMBURSEMENT_TRANSFER_WRONG_KIND,
    ),
    (
        "an_internal_transfer_is_the_wrong_kind",
        {"transaction_type": TransactionType.INTERNAL_TRANSFER},
        None,
        422,
        ErrorCode.REIMBURSEMENT_TRANSFER_WRONG_KIND,
    ),
    (
        "a_transfer_in_a_draft_is_refused",
        {"batch_status": BatchStatus.DRAFT},
        None,
        409,
        ErrorCode.REIMBURSEMENT_TRANSFER_NOT_CONFIRMED,
    ),
    (
        "a_reverted_transfer_is_refused",
        {"bank_state": BankState.REVERTED},
        None,
        409,
        ErrorCode.REIMBURSEMENT_TRANSFER_REVERTED,
    ),
    (
        "a_transfer_in_another_reimbursement_is_refused",
        {},
        "grouped",
        409,
        ErrorCode.REIMBURSEMENT_TRANSFER_ALREADY_GROUPED,
    ),
    (
        "a_transfer_filed_under_a_category_is_refused",
        {},
        "filed",
        409,
        ErrorCode.REIMBURSEMENT_TRANSFER_ALREADY_FILED,
    ),
    (
        "a_transfer_in_another_currency_is_refused",
        {"currency": Currency.EUR},
        None,
        409,
        ErrorCode.REIMBURSEMENT_CURRENCY_MISMATCH,
    ),
    (
        # Answers exactly as a transfer that does not exist.
        "another_users_transfer_reads_as_missing",
        {},
        "foreign",
        422,
        ErrorCode.REIMBURSEMENT_TRANSFER_NOT_FOUND,
    ),
    (
        # The control: an upload, once confirmed, is history.
        "a_transfer_from_a_confirmed_upload_joins",
        {"batch_status": BatchStatus.CONFIRMED},
        None,
        200,
        None,
    ),
]


@pytest.mark.parametrize(
    ("label", "overrides", "setup", "status", "code"),
    ELIGIBILITY,
    ids=[case[0] for case in ELIGIBILITY],
)
async def test_only_an_outgoing_transfer_that_paid_someone_back_can_join(
    client: AsyncClient,
    register_user,
    category_factory,
    transaction_factory,
    label: str,
    overrides: dict,
    setup: str | None,
    status: int,
    code: ErrorCode | None,
):
    """A transfer joins a Reimbursement only if it can stand for money paid
    back: anything else is refused with a code naming the reason, and the
    group is left as it was.
    """
    # Given a Reimbursement in GBP, and a candidate shaped by the case.
    user: RegisteredUser = await register_user()
    first = await _outgoing(transaction_factory, user, "-100.00")
    rid = (await _create(client, user, first.id))["id"]
    owner = await register_user() if setup == "foreign" else user
    fields = {"amount": "-30.00", "transaction_type": TRANSFER, **overrides}
    fields["amount"] = Decimal(fields["amount"])
    candidate = await transaction_factory(owner.user_id, **fields)
    if setup == "grouped":
        other = await _outgoing(transaction_factory, user, "-10.00")
        await _create(client, user, other.id, candidate.id)
    if setup == "filed":
        category = await category_factory(user.user_id)
        filed = await client.patch(
            f"/transactions/{candidate.id}",
            json={"category_id": str(category.id)},
            headers=user.headers,
        )
        assert filed.status_code == 200, filed.text

    # When it is offered to the group.
    response = await client.post(
        f"/reimbursements/{rid}/transfers",
        json={"transaction_id": str(candidate.id)},
        headers=user.headers,
    )

    # Then it joins, or is refused with its reason and the group unchanged.
    assert response.status_code == status, f"{label}: {response.text}"
    group = (
        await client.get(f"/reimbursements/{rid}", headers=user.headers)
    ).json()
    joined = str(candidate.id) in {t["id"] for t in group["transfers"]}
    assert joined is (code is None)
    if code is not None:
        assert response.json()["code"] == code
        assert response.json()["details"]["transaction_id"] == str(candidate.id)


async def test_a_reimbursement_cannot_be_created_from_a_filed_transfer(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """Creating a group runs the same eligibility rules as adding to one: a
    filed transfer is refused, never silently cleared (ADR-0005), and no
    Reimbursement is left behind.
    """
    # Given a transfer I filed under a Category.
    user: RegisteredUser = await register_user()
    transfer = await _outgoing(transaction_factory, user, "-30.00")
    category = await category_factory(user.user_id)
    filed = await client.patch(
        f"/transactions/{transfer.id}",
        json={"category_id": str(category.id)},
        headers=user.headers,
    )
    assert filed.status_code == 200, filed.text

    # When a Reimbursement is created from it.
    response = await client.post(
        "/reimbursements",
        json={"transfer_ids": [str(transfer.id)]},
        headers=user.headers,
    )

    # Then it is refused, and there is no Reimbursement.
    assert response.status_code == 409, response.text
    assert (
        response.json()["code"]
        == ErrorCode.REIMBURSEMENT_TRANSFER_ALREADY_FILED
    )
    listed = await client.get("/reimbursements", headers=user.headers)
    assert listed.json() == []


@pytest.mark.parametrize(
    ("label", "path", "category", "code"),
    [
        (
            "adding_under_an_archived_category",
            "add",
            "archived",
            ErrorCode.CATEGORY_ARCHIVED,
        ),
        (
            "adding_under_another_users_category",
            "add",
            "foreign",
            ErrorCode.TRANSACTION_CATEGORY_NOT_FOUND,
        ),
        (
            "moving_to_another_users_category",
            "edit",
            "foreign",
            ErrorCode.TRANSACTION_CATEGORY_NOT_FOUND,
        ),
    ],
)
async def test_a_purchase_takes_only_a_category_the_owner_can_use(
    client: AsyncClient,
    register_user,
    category_factory,
    transaction_factory,
    label: str,
    path: str,
    category: str,
    code: ErrorCode,
):
    """Purchase Categories follow the same rules as Transaction Categories:
    mine and not archived (spec story 77). Somebody else's reads as missing,
    so a purchase can never be used to probe or borrow it.
    """
    # Given a Reimbursement with one purchase, and a Category I cannot use.
    user: RegisteredUser = await register_user()
    other: RegisteredUser = await register_user()
    transfer = await _outgoing(transaction_factory, user, "-100.00")
    mine = await category_factory(user.user_id)
    rid = (await _create(client, user, transfer.id))["id"]
    listed = await _add_purchase(client, user, rid, "10.00", mine.id)
    purchase_id = listed.json()["purchases"][0]["id"]
    if category == "archived":
        unusable = await category_factory(user.user_id)
        archived = await client.patch(
            f"/categories/{unusable.id}",
            json={"is_active": False},
            headers=user.headers,
        )
        assert archived.status_code == 200, archived.text
    else:
        unusable = await category_factory(other.user_id)

    # When a purchase is added under it, or moved to it.
    if path == "add":
        response = await _add_purchase(client, user, rid, "10.00", unusable.id)
    else:
        response = await client.patch(
            f"/reimbursements/{rid}/purchases/{purchase_id}",
            json={"category_id": str(unusable.id)},
            headers=user.headers,
        )

    # Then it is refused with the code a Transaction would get.
    assert response.status_code == 422, f"{label}: {response.text}"
    assert response.json()["code"] == code
    group = (
        await client.get(f"/reimbursements/{rid}", headers=user.headers)
    ).json()
    assert [p["category_id"] for p in group["purchases"]] == [str(mine.id)]


async def test_a_transfer_picked_by_mistake_can_be_taken_out(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """Removing a transfer that the purchases do not need frees it, and the
    group's Status follows what is left (story 45): here the rest settles.
    A transfer not in the group is not found there.
    """
    # Given 100.00 of purchases against transfers of 100.00 and 30.00.
    user: RegisteredUser = await register_user()
    first = await _outgoing(transaction_factory, user, "-100.00")
    mistake = await _outgoing(transaction_factory, user, "-30.00")
    category = await category_factory(user.user_id)
    rid = (await _create(client, user, first.id, mistake.id))["id"]
    listed = await _add_purchase(client, user, rid, "100.00", category.id)
    assert listed.json()["settled"] is False

    # When the 30.00 is taken out.
    url = f"/reimbursements/{rid}/transfers/{mistake.id}"
    removed = await client.delete(url, headers=user.headers)

    # Then the group is settled on the 100.00 alone, and the 30.00 is free.
    assert removed.status_code == 200, removed.text
    body = removed.json()
    assert [t["id"] for t in body["transfers"]] == [str(first.id)]
    assert body["settled"] is True
    assert _statuses(body) == {TransactionStatus.CATEGORIZED}
    transactions = await client.get("/transactions", headers=user.headers)
    status = {row["id"]: row["status"] for row in transactions.json()}
    assert status[str(mistake.id)] == TransactionStatus.UNCATEGORIZED

    # And taking it out again is not found.
    again = await client.delete(url, headers=user.headers)
    assert again.status_code == 404, again.text
    assert again.json()["code"] == ErrorCode.TRANSACTION_NOT_FOUND


async def test_dissolving_is_the_way_out_and_frees_the_transfers(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """A Reimbursement never exists without a payment behind it: removing
    its last transfer is refused (story 47). Dissolving deletes it with its
    purchases, and its transfers become ordinary uncategorised transfers
    again, free to be filed directly (story 67).
    """
    # 1. Given a settled Reimbursement of one transfer.
    user: RegisteredUser = await register_user()
    transfer = await _outgoing(transaction_factory, user, "-40.00")
    category = await category_factory(user.user_id)
    rid = (await _create(client, user, transfer.id))["id"]
    settled = await _add_purchase(client, user, rid, "40.00", category.id)
    assert settled.json()["settled"] is True

    # 2. When its last transfer is removed, then that is refused.
    last = await client.delete(
        f"/reimbursements/{rid}/transfers/{transfer.id}", headers=user.headers
    )
    assert last.status_code == 409, last.text
    assert last.json()["code"] == ErrorCode.REIMBURSEMENT_LAST_TRANSFER

    # 3. When it is dissolved, then it is gone.
    dissolved = await client.delete(
        f"/reimbursements/{rid}", headers=user.headers
    )
    assert dissolved.status_code == 204, dissolved.text
    gone = await client.get(f"/reimbursements/{rid}", headers=user.headers)
    assert gone.status_code == 404, gone.text
    assert gone.json()["code"] == ErrorCode.REIMBURSEMENT_NOT_FOUND

    # 4. And the transfer is uncategorised again, and can be filed directly.
    transactions = await client.get("/transactions", headers=user.headers)
    status = {row["id"]: row["status"] for row in transactions.json()}
    assert status[str(transfer.id)] == TransactionStatus.UNCATEGORIZED
    filed = await client.patch(
        f"/transactions/{transfer.id}",
        json={"category_id": str(category.id)},
        headers=user.headers,
    )
    assert filed.status_code == 200, filed.text


async def test_another_users_reimbursement_reads_as_missing(
    client: AsyncClient, register_user, transaction_factory
):
    """Somebody else's Reimbursement answers exactly like one that does not
    exist, for reading and for writing (story 78), and never shows in my
    list."""
    # Given another user's Reimbursement.
    owner: RegisteredUser = await register_user()
    stranger: RegisteredUser = await register_user()
    transfer = await _outgoing(transaction_factory, owner, "-20.00")
    rid = (await _create(client, owner, transfer.id))["id"]

    # When I read it, dissolve it and list mine.
    read = await client.get(f"/reimbursements/{rid}", headers=stranger.headers)
    dissolve = await client.delete(
        f"/reimbursements/{rid}", headers=stranger.headers
    )
    listed = await client.get("/reimbursements", headers=stranger.headers)

    # Then it is not found, and not listed.
    for response in (read, dissolve):
        assert response.status_code == 404, response.text
        assert response.json()["code"] == ErrorCode.REIMBURSEMENT_NOT_FOUND
    assert listed.json() == []
