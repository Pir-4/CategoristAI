"""The /reimbursements endpoints end to end: grouping transfers, listing the
purchases they paid for, settlement, and the transfers' Status following it.

Transfers and Categories are seeded through the models (see the factories in
conftest): the only API path to a Transaction is a CSV upload. Every write
that can move a Reimbursement's totals must run the settlement check, so the
write-path table holds one case per path; breaking the call on a path turns
exactly its case red. The write-path, eligibility and purchase-Category
tables live in `tests/test_data/reimbursement_cases.py`. Failures are pinned
by their `code`.
"""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app.core import (
    ErrorCode,
    TransactionStatus,
    TransactionType,
)
from tests.helpers import RegisteredUser
from tests.test_data.reimbursement_cases import (
    ELIGIBILITY_CASES,
    PURCHASE_CATEGORY_CASES,
    WRITE_PATH_CASES,
    EligibilityCase,
    PurchaseCategoryCase,
    WritePathCase,
)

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


def _fill(value, ids: dict[str, str]):
    if isinstance(value, str):
        return value.format(**ids)
    if isinstance(value, dict):
        return {key: _fill(item, ids) for key, item in value.items()}
    return value


@pytest.mark.parametrize(
    "case", WRITE_PATH_CASES, ids=[case.id for case in WRITE_PATH_CASES]
)
async def test_every_write_that_moves_the_totals_runs_the_settlement_check(
    client: AsyncClient,
    register_user,
    category_factory,
    transaction_factory,
    case: WritePathCase,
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
        case.method,
        _fill(case.url, ids),
        json=_fill(case.body, ids),
        headers=user.headers,
    )

    # Then it is refused with its code, or accepted.
    assert response.status_code == case.status, response.text
    if case.code is not None:
        assert response.json()["code"] == case.code

    # And the group reads as the change left it, its Status with it.
    after = await client.get(
        f"/reimbursements/{ids['rid']}", headers=user.headers
    )
    group = after.json()
    assert (
        group["transfers_total"],
        group["purchases_total"],
    ) == case.totals
    assert group["settled"] is case.settled
    expected = (
        TransactionStatus.CATEGORIZED
        if case.settled
        else TransactionStatus.UNCATEGORIZED
    )
    assert _statuses(group) == {expected}


@pytest.mark.parametrize(
    "case", ELIGIBILITY_CASES, ids=[case.id for case in ELIGIBILITY_CASES]
)
async def test_only_an_outgoing_transfer_that_paid_someone_back_can_join(
    client: AsyncClient,
    register_user,
    category_factory,
    transaction_factory,
    case: EligibilityCase,
):
    """A transfer joins a Reimbursement only if it can stand for money paid
    back: anything else is refused with a code naming the reason, and the
    group is left as it was.
    """
    # Given a Reimbursement in GBP, and a candidate shaped by the case.
    user: RegisteredUser = await register_user()
    first = await _outgoing(transaction_factory, user, "-100.00")
    rid = (await _create(client, user, first.id))["id"]
    owner = await register_user() if case.setup == "foreign" else user
    candidate = await transaction_factory(owner.user_id, **case.candidate)
    if case.setup == "grouped":
        other = await _outgoing(transaction_factory, user, "-10.00")
        await _create(client, user, other.id, candidate.id)
    if case.setup == "filed":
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
    assert response.status_code == case.status, response.text
    group = (
        await client.get(f"/reimbursements/{rid}", headers=user.headers)
    ).json()
    joined = str(candidate.id) in {t["id"] for t in group["transfers"]}
    assert joined is (case.code is None)
    if case.code is not None:
        assert response.json()["code"] == case.code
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
    ("amount", "category", "code"),
    [
        ("30.01", "mine", ErrorCode.REIMBURSEMENT_PURCHASES_EXCEED_TRANSFERS),
        ("30.00", "missing", ErrorCode.TRANSACTION_CATEGORY_NOT_FOUND),
    ],
    ids=["purchase_past_the_transfer", "purchase_under_no_category"],
)
async def test_a_refused_first_purchase_leaves_no_reimbursement_behind(
    client: AsyncClient,
    register_user,
    category_factory,
    transaction_factory,
    amount: str,
    category: str,
    code: ErrorCode,
):
    """A Reimbursement is created together with its first purchases or not at
    all: an empty one left behind would block filing the transfer directly.
    """
    # Given an outgoing transfer of 30.00.
    user: RegisteredUser = await register_user()
    transfer = await _outgoing(transaction_factory, user, "-30.00")
    mine = await category_factory(user.user_id)
    category_id = mine.id if category == "mine" else uuid4()

    # When a Reimbursement is created with a purchase that cannot be listed.
    response = await client.post(
        "/reimbursements",
        json={
            "transfer_ids": [str(transfer.id)],
            "purchases": [{"amount": amount, "category_id": str(category_id)}],
        },
        headers=user.headers,
    )

    # Then it is refused, and there is no Reimbursement.
    assert response.json().get("code") == code, response.text
    listed = await client.get("/reimbursements", headers=user.headers)
    assert listed.json() == []

    # And the transfer can still be filed as an ordinary one.
    filed = await client.patch(
        f"/transactions/{transfer.id}",
        json={"category_id": str(mine.id)},
        headers=user.headers,
    )
    assert filed.status_code == 200, filed.text


async def test_a_purchase_without_a_day_takes_that_of_the_earliest_transfer(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """The owner files weekly, so a purchase left without a day counts on the
    Purchase Day of the transfer that paid for it, the earliest of several:
    not today, and not the day the bank booked it.
    """
    # 1. Given two transfers, the earlier one booked in the next month.
    user: RegisteredUser = await register_user()
    category = await category_factory(user.user_id)
    later = await transaction_factory(
        user.user_id,
        amount=Decimal("-30.00"),
        transaction_type=TRANSFER,
        start_date=datetime(2026, 3, 2, 12, 0),
    )
    earlier = await transaction_factory(
        user.user_id,
        amount=Decimal("-70.00"),
        transaction_type=TRANSFER,
        start_date=datetime(2026, 2, 27, 23, 30),
    )
    earlier.completed_date = datetime(2026, 3, 1, 6, 0)

    # 2. When a Reimbursement is created from them with its purchases, one
    #    without a day, then that one takes the earlier transfer's; the other
    #    keeps its own. The purchases account for all of it.
    response = await client.post(
        "/reimbursements",
        json={
            "transfer_ids": [str(later.id), str(earlier.id)],
            "purchases": [
                {"amount": "60.00", "category_id": str(category.id)},
                {
                    "amount": "40.00",
                    "category_id": str(category.id),
                    "date": "2026-01-15",
                },
            ],
        },
        headers=user.headers,
    )
    assert response.status_code == 200, response.text
    body = response.json()
    days = {p["amount"]: p["date"] for p in body["purchases"]}
    assert days == {"60.00": "2026-02-27", "40.00": "2026-01-15"}
    assert body["settled"] is True
    assert _statuses(body) == {TransactionStatus.CATEGORIZED}

    # 3. And so does one added to it afterwards.
    rid = body["id"]
    own_day = next(p for p in body["purchases"] if p["amount"] == "40.00")
    removed = await client.delete(
        f"/reimbursements/{rid}/purchases/{own_day['id']}", headers=user.headers
    )
    assert removed.status_code == 200, removed.text
    added = await _add_purchase(client, user, rid, "40.00", category.id)
    assert {p["date"] for p in added.json()["purchases"]} == {"2026-02-27"}


async def test_purchases_of_one_day_are_listed_as_they_were_entered(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """Purchases are listed by day, and most of a split share one: a new one
    comes last there, not at a random place among those already read.
    """
    # Given a split with two purchases, entered together.
    user: RegisteredUser = await register_user()
    category = await category_factory(user.user_id)
    transfer = await _outgoing(transaction_factory, user, "-100.00")
    entered = ["7.00", "3.00", "9.00", "1.00", "8.00", "2.00"]
    created = await client.post(
        "/reimbursements",
        json={
            "transfer_ids": [str(transfer.id)],
            "purchases": [
                {"amount": amount, "category_id": str(category.id)}
                for amount in entered[:2]
            ],
        },
        headers=user.headers,
    )
    assert created.status_code == 200, created.text

    # When more are added one by one.
    for amount in entered[2:]:
        body = (
            await _add_purchase(
                client, user, created.json()["id"], amount, category.id
            )
        ).json()

    # Then they are listed in that order.
    assert [p["amount"] for p in body["purchases"]] == entered


@pytest.mark.parametrize(
    "case",
    PURCHASE_CATEGORY_CASES,
    ids=[case.id for case in PURCHASE_CATEGORY_CASES],
)
async def test_a_purchase_takes_only_a_category_the_owner_can_use(
    client: AsyncClient,
    register_user,
    category_factory,
    transaction_factory,
    case: PurchaseCategoryCase,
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
    if case.category == "archived":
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
    if case.path == "add":
        response = await _add_purchase(client, user, rid, "10.00", unusable.id)
    else:
        response = await client.patch(
            f"/reimbursements/{rid}/purchases/{purchase_id}",
            json={"category_id": str(unusable.id)},
            headers=user.headers,
        )

    # Then it is refused with the code a Transaction would get.
    assert response.status_code == case.status, response.text
    assert response.json()["code"] == case.code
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


async def test_a_purchase_is_found_only_under_its_own_reimbursement(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """A purchase path names the Reimbursement and the purchase, and both
    must match: my purchase named under my other Reimbursement is not found,
    for editing or deleting. Otherwise an edit through the wrong group would
    change a purchase the settlement check of its own group never saw.
    """
    # Given two of my Reimbursements, a purchase in the first.
    user: RegisteredUser = await register_user()
    category = await category_factory(user.user_id)
    first = await _outgoing(transaction_factory, user, "-100.00")
    second = await _outgoing(transaction_factory, user, "-100.00")
    rid = (await _create(client, user, first.id))["id"]
    other_rid = (await _create(client, user, second.id))["id"]
    listed = await _add_purchase(client, user, rid, "40.00", category.id)
    purchase_id = listed.json()["purchases"][0]["id"]

    # When it is edited and deleted through the second.
    url = f"/reimbursements/{other_rid}/purchases/{purchase_id}"
    edited = await client.patch(
        url, json={"amount": "10.00"}, headers=user.headers
    )
    deleted = await client.delete(url, headers=user.headers)

    # Then neither finds it, and it is untouched in the first.
    for response in (edited, deleted):
        assert response.status_code == 404, response.text
        assert (
            response.json()["code"] == ErrorCode.REIMBURSED_PURCHASE_NOT_FOUND
        )
    group = (
        await client.get(f"/reimbursements/{rid}", headers=user.headers)
    ).json()
    assert [(p["id"], p["amount"]) for p in group["purchases"]] == [
        (purchase_id, "40.00")
    ]


async def test_null_clears_a_purchases_merchant_and_description(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """A purchase's merchant and description are optional, so `null` clears
    them; its amount always holds a value, so `null` there changes nothing
    (spec story 54, the partial-update contract of the other endpoints).
    """
    # Given a purchase with a merchant and a description.
    user: RegisteredUser = await register_user()
    category = await category_factory(user.user_id)
    transfer = await _outgoing(transaction_factory, user, "-100.00")
    rid = (await _create(client, user, transfer.id))["id"]
    listed = await client.post(
        f"/reimbursements/{rid}/purchases",
        json={
            "amount": "25.00",
            "category_id": str(category.id),
            "merchant": "auto_test_merchant",
            "description": "auto_test description",
        },
        headers=user.headers,
    )
    assert listed.status_code == 200, listed.text
    purchase_id = listed.json()["purchases"][0]["id"]

    # When both are sent as null, and the amount too.
    response = await client.patch(
        f"/reimbursements/{rid}/purchases/{purchase_id}",
        json={"merchant": None, "description": None, "amount": None},
        headers=user.headers,
    )

    # Then both are cleared and the amount is kept.
    assert response.status_code == 200, response.text
    (purchase,) = response.json()["purchases"]
    assert (purchase["merchant"], purchase["description"]) == (None, None)
    assert purchase["amount"] == "25.00"
