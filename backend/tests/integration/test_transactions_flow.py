"""The /transactions endpoints end to end: ownership, category authorisation,
partial edits and the identity constraint.

Transactions and categories are seeded through the models (see the factories
in conftest): no endpoint creates either for a user other than the caller, and
"a row that is not yours" is the whole point of most of these cases. Failures
are pinned by their `code`, never by status alone.
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ErrorCode, TransactionStatus, TransactionType
from tests.helpers import RegisteredUser
from tests.test_data.ledger import SEED_AMOUNT
from tests.test_data.transaction_cases import FILEABLE, QUEUE_CASES, QueueCase

pytestmark = pytest.mark.asyncio(loop_scope="session")

UNKNOWN_ID = "00000000-0000-0000-0000-000000000000"

EDITED_MERCHANT = "auto_test_merchant"

# Every field of TransactionUpdate whose column cannot hold a null, sent as
# null. `category_id` is left out: a null there clears the Category.
NON_NULLABLE_FIELDS_NULL = {"merchant": None, "amount": None, "fee": None}


async def test_a_category_owned_by_someone_else_cannot_be_attached(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """The authorisation hole: a foreign category_id must not be attachable.

    A foreign key only proves the category exists *somewhere*, so without the
    `user_id` predicate in `owned_category` this 422 becomes a 200 and one
    user's transaction ends up filed under another user's category.

    The answer must also be identical to the one for a category that exists
    nowhere - a different code, status or message would turn the endpoint into
    an oracle for probing other people's category ids.
    """
    # Given a victim's category, the attacker's own, and the attacker's row.
    victim: RegisteredUser = await register_user()
    attacker: RegisteredUser = await register_user()
    victim_category = await category_factory(victim.user_id)
    own_category = await category_factory(attacker.user_id)
    transaction = await transaction_factory(attacker.user_id)
    url = f"/transactions/{transaction.id}"

    # When the attacker attaches the stolen category, a missing one, its own.
    stolen = await client.patch(
        url,
        json={"category_id": str(victim_category.id)},
        headers=attacker.headers,
    )
    ghost = await client.patch(
        url, json={"category_id": UNKNOWN_ID}, headers=attacker.headers
    )
    owned = await client.patch(
        url,
        json={"category_id": str(own_category.id)},
        headers=attacker.headers,
    )

    # Then the stolen one is refused exactly like the missing one.
    assert stolen.status_code == 422, stolen.text
    assert stolen.json()["code"] == ErrorCode.TRANSACTION_CATEGORY_NOT_FOUND
    assert (stolen.status_code, stolen.json()["code"]) == (
        ghost.status_code,
        ghost.json()["code"],
    )
    assert stolen.json()["message"] == ghost.json()["message"]

    # The caller's own category still works - the fix must not lock everyone
    # out - and it is what the stored row ends up carrying.
    assert owned.status_code == 200, owned.text
    assert owned.json()["category_id"] == str(own_category.id)

    listed = await client.get("/transactions", headers=attacker.headers)
    stored = {row["id"]: row["category_id"] for row in listed.json()}
    assert stored[str(transaction.id)] == str(own_category.id)


@pytest.mark.parametrize("transaction_type", list(TransactionType), ids=str)
async def test_only_money_crossing_the_edge_of_the_accounts_can_be_filed(
    client: AsyncClient,
    register_user,
    category_factory,
    transaction_factory,
    transaction_type: TransactionType,
):
    """A Category is accepted on spending, income, refunds and external
    transfers, and refused on Internal Transfers, the Opening Balance and
    interest, which would otherwise distort every Category total.

    The refusal is a coded 422 that names the type, so the owner knows why.
    """
    # Given one of my Categories and a Transaction of this type.
    user: RegisteredUser = await register_user()
    category = await category_factory(user.user_id)
    transaction = await transaction_factory(
        user.user_id, transaction_type=transaction_type
    )

    # When I file the Transaction under the Category.
    response = await client.patch(
        f"/transactions/{transaction.id}",
        json={"category_id": str(category.id)},
        headers=user.headers,
    )

    # Then it is filed, or refused with the type named.
    if FILEABLE[transaction_type]:
        assert response.status_code == 200, response.text
        assert response.json()["category_id"] == str(category.id)
    else:
        assert response.status_code == 422, response.text
        body = response.json()
        assert body["code"] == ErrorCode.TRANSACTION_TYPE_NOT_CATEGORISABLE
        assert body["details"]["transaction_type"] == transaction_type


async def test_an_archived_category_takes_no_new_transactions_and_keeps_its_own(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """Archiving stops a Category collecting Transactions, and refiles
    nothing: a Transaction already filed under it keeps it, and editing that
    Transaction with its own Category sent back is not a new assignment.
    """
    # 1. Given a Category with one Transaction filed under it, and one not.
    user: RegisteredUser = await register_user()
    category = await category_factory(user.user_id)
    filed = await transaction_factory(user.user_id)
    unfiled = await transaction_factory(
        user.user_id, account_id=filed.account_id
    )
    filing = await client.patch(
        f"/transactions/{filed.id}",
        json={"category_id": str(category.id)},
        headers=user.headers,
    )
    assert filing.status_code == 200, filing.text

    # 2. When the Category is archived.
    archived = await client.patch(
        f"/categories/{category.id}",
        json={"is_active": False},
        headers=user.headers,
    )
    assert archived.status_code == 200, archived.text

    # 3. Then filing another Transaction under it is refused, naming it.
    refused = await client.patch(
        f"/transactions/{unfiled.id}",
        json={"category_id": str(category.id)},
        headers=user.headers,
    )
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == ErrorCode.CATEGORY_ARCHIVED
    assert refused.json()["details"]["category_id"] == str(category.id)

    # 4. And the filed one, edited with its Category sent back as it is,
    #    still carries it.
    edited = await client.patch(
        f"/transactions/{filed.id}",
        json={"merchant": EDITED_MERCHANT, "category_id": str(category.id)},
        headers=user.headers,
    )
    assert edited.status_code == 200, edited.text
    listed = await client.get("/transactions", headers=user.headers)
    stored = {row["id"]: row["category_id"] for row in listed.json()}
    assert stored[str(filed.id)] == str(category.id)
    assert stored[str(unfiled.id)] is None


async def test_the_status_follows_the_category_and_null_clears_it(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """Whether a Transaction is categorised follows from its Category, so it
    can never contradict what the Transaction holds.

    The client no longer writes `status`. A field left out stays as it is,
    while `category_id: null` clears the Category: "not sent" and "sent as
    null" are different requests.
    """
    # 1. Given an uncategorised Transaction, when it is filed, then it is
    #    categorised.
    user: RegisteredUser = await register_user()
    category = await category_factory(user.user_id)
    transaction = await transaction_factory(user.user_id)
    url = f"/transactions/{transaction.id}"
    filed = await client.patch(
        url, json={"category_id": str(category.id)}, headers=user.headers
    )
    assert filed.status_code == 200, filed.text
    assert filed.json()["status"] == TransactionStatus.CATEGORIZED

    # 2. When only the merchant is edited, the Category stays.
    edited = await client.patch(
        url, json={"merchant": EDITED_MERCHANT}, headers=user.headers
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["category_id"] == str(category.id)
    assert edited.json()["status"] == TransactionStatus.CATEGORIZED

    # 3. When the status is sent by hand, the request is refused.
    by_hand = await client.patch(
        url,
        json={"status": str(TransactionStatus.UNCATEGORIZED)},
        headers=user.headers,
    )
    assert by_hand.status_code == 422, by_hand.text
    assert by_hand.json()["code"] == ErrorCode.REQUEST_VALIDATION_FAILED

    # 4. When the Category is sent as null, it is cleared and the
    #    Transaction is uncategorised again.
    cleared = await client.patch(
        url, json={"category_id": None}, headers=user.headers
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["category_id"] is None
    assert cleared.json()["status"] == TransactionStatus.UNCATEGORIZED


async def test_a_note_is_kept_until_it_is_cleared(
    client: AsyncClient, register_user, transaction_factory
):
    """The owner's own words on a Transaction of any type, one that takes no
    Category included, stay as written until they are changed or cleared.

    A refusal does not repeat them: what it answers with is what is logged.
    """
    # 1. Given a transfer between my Accounts, when I write a Note on it of
    #    the longest length, then it is stored without the spaces around it.
    user: RegisteredUser = await register_user()
    transaction = await transaction_factory(
        user.user_id, transaction_type=TransactionType.INTERNAL_TRANSFER
    )
    longest = "n" * 200

    async def patch(body: dict):
        return await client.patch(
            f"/transactions/{transaction.id}", json=body, headers=user.headers
        )

    async def stored() -> str | None:
        listed = await client.get("/transactions", headers=user.headers)
        [row] = listed.json()
        return row["note"]

    written = await patch({"note": f" {longest}\n"})
    assert written.status_code == 200, written.text
    assert written.json()["note"] == longest

    # 2. When one a character longer is sent, it is refused, not repeated,
    #    and the Note stays.
    refused = await patch({"note": longest + "n"})
    assert refused.status_code == 422, refused.text
    assert refused.json()["code"] == ErrorCode.REQUEST_VALIDATION_FAILED
    assert longest not in refused.text
    assert await stored() == longest

    # 3. When something else is edited, the Note stays too.
    edited = await patch({"merchant": EDITED_MERCHANT})
    assert edited.status_code == 200, edited.text
    assert await stored() == longest

    # 4. When it is sent as null, or as nothing but spaces, there is none.
    for nothing in (None, "  "):
        assert (await patch({"note": "Lunch in town"})).status_code == 200
        cleared = await patch({"note": nothing})
        assert cleared.status_code == 200, cleared.text
        assert await stored() is None


@pytest.mark.parametrize(
    ("label", "target", "body"),
    [
        ("unknown_id", "unknown", {"merchant": EDITED_MERCHANT}),
        # An empty body must not short-circuit the ownership lookup.
        ("unknown_id_with_empty_body", "unknown", {}),
        # Somebody else's transaction is a 404, not a 403: a 403 would
        # confirm the id exists and make transactions enumerable.
        ("another_users_transaction", "foreign", {"merchant": EDITED_MERCHANT}),
    ],
)
async def test_patching_a_transaction_that_is_not_yours_is_not_found(
    client: AsyncClient,
    register_user,
    transaction_factory,
    label: str,
    target: str,
    body: dict,
):
    """Another user's transaction answers exactly like a missing one: a 404.

    A 403 would confirm the id exists and make transactions enumerable.
    """
    # Given a transaction that belongs to another user.
    user: RegisteredUser = await register_user()
    other: RegisteredUser = await register_user()
    foreign = await transaction_factory(other.user_id)
    transaction_id = str(foreign.id) if target == "foreign" else UNKNOWN_ID

    # When the caller patches it, or an id that exists nowhere.
    response = await client.patch(
        f"/transactions/{transaction_id}", json=body, headers=user.headers
    )

    # Then both are not found, with the same code.
    assert response.status_code == 404, f"{label}: {response.text}"
    assert response.json()["code"] == ErrorCode.TRANSACTION_NOT_FOUND


@pytest.mark.parametrize(
    ("label", "body"),
    [
        ("empty_object", {}),
        ("non_nullable_fields_null", NON_NULLABLE_FIELDS_NULL),
    ],
)
async def test_an_empty_transaction_patch_returns_the_row_unchanged(
    client: AsyncClient,
    register_user,
    transaction_factory,
    label: str,
    body: dict,
):
    """Nothing to apply is a 200, not a write of NULLs.

    A null on a field that cannot hold one changes nothing: written through,
    it would hit a NOT NULL column and fail, so the returned row is compared
    field by field.
    """
    # Given a transaction.
    user: RegisteredUser = await register_user()
    transaction = await transaction_factory(user.user_id)
    merchant = transaction.merchant

    # When a patch with nothing to apply arrives.
    response = await client.patch(
        f"/transactions/{transaction.id}", json=body, headers=user.headers
    )

    # Then the row comes back exactly as it was.
    assert response.status_code == 200, f"{label}: {response.text}"
    assert response.json()["merchant"] == merchant
    assert response.json()["category_id"] is None
    assert response.json()["status"] == str(TransactionStatus.UNCATEGORIZED)


async def test_editing_a_merchant_into_an_existing_identity_is_a_duplicate(
    client: AsyncClient, register_user, transaction_factory
):
    """Two rows that differ only by merchant must not be merged by an edit.

    Identity is (account_id, start_date, merchant, amount, fee, occurrence),
    and the real savings exports do contain rows identical in everything but
    the description - so renaming one onto another is reachable. The unique
    violation has to be translated into a 409, not left to surface as a 500.
    """
    # Given two rows identical in everything but the merchant.
    user: RegisteredUser = await register_user()
    first = await transaction_factory(user.user_id, merchant="auto_test_shop_a")
    second = await transaction_factory(
        user.user_id, account_id=first.account_id, merchant="auto_test_shop_b"
    )
    target_url = f"/transactions/{second.id}"

    # When the second is renamed onto the first.
    response = await client.patch(
        target_url, json={"merchant": first.merchant}, headers=user.headers
    )

    # Then it is a coded 409 naming the field, not a 500.
    assert response.status_code == 409, response.text
    body = response.json()
    assert body["code"] == ErrorCode.DUPLICATE_TRANSACTION
    # The response has to name what the caller sent, not just that it failed.
    assert body["details"]["fields"] == ["merchant"]
    assert "Traceback" not in body["message"]


async def test_listing_transactions_returns_only_the_callers_own(
    client: AsyncClient, register_user, transaction_factory
):
    """The list is scoped to its caller: another user's transaction never
    shows up in it."""
    # Given a transaction of mine and one of another user's.
    user: RegisteredUser = await register_user()
    other: RegisteredUser = await register_user()
    mine = await transaction_factory(user.user_id)
    theirs = await transaction_factory(other.user_id)

    # When I list transactions.
    response = await client.get("/transactions", headers=user.headers)

    # Then mine is there and theirs is not.
    assert response.status_code == 200, response.text
    listed = {row["id"] for row in response.json()}
    assert str(mine.id) in listed
    assert str(theirs.id) not in listed


async def _file_from(
    client: AsyncClient, user: RegisteredUser, account_id: UUID, day: date
) -> None:
    """Set the Filing Start of one of the user's Accounts."""
    response = await client.patch(
        f"/accounts/{account_id}",
        json={"filing_start": day.isoformat()},
        headers=user.headers,
    )
    assert response.status_code == 200, response.text


async def _left_to_file(
    client: AsyncClient, user: RegisteredUser
) -> dict[str, int]:
    """The number each of the user's Accounts shows, by its id."""
    response = await client.get("/accounts/left-to-file", headers=user.headers)
    assert response.status_code == 200, response.text
    return {each["account_id"]: each["count"] for each in response.json()}


async def test_a_payment_covers_several_months_while_it_has_a_category(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """The owner says a payment covers several months (GLOSSARY: Spread
    Payment), changes it and takes it back. The mark needs a Category and goes
    with it, survives every other edit, and moves no money.
    """
    # 1. Given a payment of March on an Account filed from years later.
    user: RegisteredUser = await register_user()
    category = await category_factory(user.user_id)
    other = await category_factory(user.user_id)
    transaction = await transaction_factory(
        user.user_id, start_date=datetime(2026, 3, 31, 23, 50)
    )
    await _file_from(client, user, transaction.account_id, date(2030, 1, 1))

    async def patch(body: dict):
        return await client.patch(
            f"/transactions/{transaction.id}", json=body, headers=user.headers
        )

    async def spread_after(body: dict) -> dict | None:
        response = await patch(body)
        assert response.status_code == 200, response.text
        listed = await client.get("/transactions", headers=user.headers)
        [row] = listed.json()
        assert response.json() == row
        return row["spread"]

    async def balance() -> dict:
        response = await client.get(
            f"/accounts/{transaction.account_id}/balance", headers=user.headers
        )
        assert response.status_code == 200, response.text
        return response.json()

    worth = await balance()

    # 2. When it is marked without a Category, or while losing the one it
    #    has, then it is refused by a code of its own and nothing changes.
    year = {"spread": {"months": 12}}
    unfiled = await patch(year)
    assert unfiled.status_code == 409, unfiled.text
    assert unfiled.json()["code"] == ErrorCode.SPREAD_WITHOUT_CATEGORY
    assert unfiled.json()["details"] == {"transaction_id": str(transaction.id)}
    assert await spread_after({"category_id": str(category.id)}) is None
    losing_it = await patch({"category_id": None, **year})
    assert losing_it.json()["code"] == ErrorCode.SPREAD_WITHOUT_CATEGORY

    # 3. When it has a Category, it is marked from the month it was made in,
    #    or from the month the owner names by any of its days.
    march = {"months": 12, "first_month": "2026-03-01"}
    assert await spread_after(year) == march
    ahead = {"months": 2, "first_month": "2026-05-01"}
    named = {"spread": {"months": 2, "first_month": "2026-05-17"}}
    assert await spread_after(named) == ahead

    # 4. When anything else is edited, the Category itself included, it stays.
    assert await spread_after({"note": "Rent"}) == ahead
    assert await spread_after({"category_id": str(other.id)}) == ahead

    # 5. When it is taken back, the Category stays.
    assert await spread_after({"spread": None}) is None
    assert (await patch({})).json()["category_id"] == str(other.id)

    # 6. When the Category is cleared, the mark goes, and does not come back
    #    with another one.
    assert await spread_after(year) == march
    assert await spread_after({"category_id": None}) is None
    assert await spread_after({"category_id": str(category.id)}) is None

    # 7. And the Balance is what it was, marked too.
    assert await spread_after(year) == march
    assert await balance() == worth


@pytest.mark.parametrize(
    ("spread", "status_code"),
    [
        ({"months": 1}, 422),
        ({"months": 2}, 200),
        ({"months": 60}, 200),
        ({"months": 61}, 422),
        # Its last month would be past the last date there is.
        ({"months": 60, "first_month": "9999-01-01"}, 422),
    ],
)
async def test_a_payment_covers_from_two_to_sixty_months(
    client: AsyncClient,
    register_user,
    category_factory,
    transaction_factory,
    spread: dict,
    status_code: int,
):
    """One month is no spreading, and more than five years is a slip."""
    # Given a payment with a Category.
    user: RegisteredUser = await register_user()
    category = await category_factory(user.user_id)
    transaction = await transaction_factory(user.user_id)

    # When it is marked as covering these months.
    response = await client.patch(
        f"/transactions/{transaction.id}",
        json={"category_id": str(category.id), "spread": spread},
        headers=user.headers,
    )

    # Then only what is within the limits is taken.
    assert response.status_code == status_code, response.text


# The setups that put the Transaction in a Reimbursement, as a transfer
# that paid someone back.
GROUPED = ("open_group", "settled_group")


@pytest.mark.parametrize(
    "case", QUEUE_CASES, ids=[case.id for case in QUEUE_CASES]
)
async def test_the_uncategorised_queue_holds_only_what_still_needs_filing(
    client: AsyncClient,
    session: AsyncSession,
    register_user,
    category_factory,
    transaction_factory,
    case: QueueCase,
):
    """`?status=uncategorized` lists what is left to file, one Transaction
    at a time: a fileable type that moved money, confirmed, no Category, not
    in a settled Reimbursement, made on or after the Account's Filing Start.
    The number shown beside the Account is the length of that list, whatever
    the case.

    Each case asks for the queue of the one Account its Transaction is on,
    as the owner files one Account at a time; a listed row names the
    Reimbursement it belongs to.
    """
    # Given one Transaction, alone on its Account, shaped by `setup`.
    user: RegisteredUser = await register_user()
    transaction = await transaction_factory(
        user.user_id,
        transaction_type=case.transaction_type,
        amount=Decimal("-100.00") if case.setup in GROUPED else SEED_AMOUNT,
        bank_state=case.bank_state,
        batch_status=case.batch_status,
        start_date=case.start_date,
        completed_date=case.completed_date,
    )
    if case.filing_start is not None:
        await _file_from(
            client, user, transaction.account_id, case.filing_start
        )
    reimbursement_id = None
    if case.setup == "filed":
        category = await category_factory(user.user_id)
        filed = await client.patch(
            f"/transactions/{transaction.id}",
            json={"category_id": str(category.id)},
            headers=user.headers,
        )
        assert filed.status_code == 200, filed.text
    elif case.setup == "marked_by_hand":
        transaction.status = TransactionStatus.CATEGORIZED
        await session.flush()
    elif case.setup in GROUPED:
        # 60.00 of the 100.00 accounted for, or a 30.00 top-up and 130.00
        # of purchases. The top-up sits on another Account: settled is read
        # from the whole group, not from the Account the queue is asked for.
        category = await category_factory(user.user_id)
        transfer_ids, purchase = [transaction.id], "60.00"
        if case.setup == "settled_group":
            top_up = await transaction_factory(
                user.user_id,
                transaction_type=TransactionType.EXTERNAL_TRANSFER,
                amount=Decimal("-30.00"),
            )
            transfer_ids, purchase = [transaction.id, top_up.id], "130.00"
        created = await client.post(
            "/reimbursements",
            json={"transfer_ids": [str(t) for t in transfer_ids]},
            headers=user.headers,
        )
        assert created.status_code == 200, created.text
        reimbursement_id = created.json()["id"]
        bought = await client.post(
            f"/reimbursements/{reimbursement_id}/purchases",
            json={"amount": purchase, "category_id": str(category.id)},
            headers=user.headers,
        )
        assert bought.status_code == 200, bought.text

    # When I ask for that Account's uncategorised queue.
    response = await client.get(
        "/transactions",
        params={
            "status": str(TransactionStatus.UNCATEGORIZED),
            "account_id": str(transaction.account_id),
        },
        headers=user.headers,
    )

    # Then it holds the Transaction exactly when it still needs filing.
    assert response.status_code == 200, response.text
    queue = [(row["id"], row["reimbursement_id"]) for row in response.json()]
    expected = [(str(transaction.id), reimbursement_id)] if case.queued else []
    assert queue == expected

    # And the Account's count says the same.
    counts = await _left_to_file(client, user)
    assert counts[str(transaction.account_id)] == len(expected)


async def test_each_account_of_mine_has_its_own_number_left_to_file(
    client: AsyncClient, register_user, transaction_factory
):
    """The numbers lead the owner to where work is waiting: each Account has
    its own, one with nothing left says zero, and another User's Accounts are
    not there at all. A Filing Start is its Account's alone.
    """
    # Given two Transactions to file on one Account of mine, one just as old
    # but before the Filing Start on another, and one on another User's.
    user: RegisteredUser = await register_user()
    other: RegisteredUser = await register_user()
    waiting = await transaction_factory(user.user_id)
    await transaction_factory(user.user_id, account_id=waiting.account_id)
    done = await transaction_factory(user.user_id)
    await _file_from(client, user, done.account_id, date(2027, 1, 1))
    await transaction_factory(other.user_id)

    # When I ask what is left to file, then it is told Account by Account.
    assert await _left_to_file(client, user) == {
        str(waiting.account_id): 2,
        str(done.account_id): 0,
    }


async def test_the_list_narrows_to_one_account_or_one_category_of_mine(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """`?account_id=` keeps one Account's Transactions, so a statement is
    filed one at a time; `?category_id=` keeps what is filed under one
    Category, for review.

    Another user's Account or Category answers as a missing one, a 404, so
    the filters cannot be used to probe for other people's ids.
    """
    # 1. Given an unfiled and a filed Transaction on one Account, and one
    #    filed under the same Category on another Account.
    user: RegisteredUser = await register_user()
    other: RegisteredUser = await register_user()
    category = await category_factory(user.user_id)
    unfiled = await transaction_factory(user.user_id)
    filed_here = await transaction_factory(
        user.user_id, account_id=unfiled.account_id
    )
    filed_elsewhere = await transaction_factory(user.user_id)
    for transaction in (filed_here, filed_elsewhere):
        filed = await client.patch(
            f"/transactions/{transaction.id}",
            json={"category_id": str(category.id)},
            headers=user.headers,
        )
        assert filed.status_code == 200, filed.text

    # 2. When the list is narrowed to the Account, then it holds that
    #    Account's two.
    by_account = await client.get(
        "/transactions",
        params={"account_id": str(unfiled.account_id)},
        headers=user.headers,
    )
    assert by_account.status_code == 200, by_account.text
    assert {row["id"] for row in by_account.json()} == {
        str(unfiled.id),
        str(filed_here.id),
    }

    # 3. When it is narrowed to the Category, then it holds the two filed
    #    under it, from both Accounts.
    by_category = await client.get(
        "/transactions",
        params={"category_id": str(category.id)},
        headers=user.headers,
    )
    assert by_category.status_code == 200, by_category.text
    assert {row["id"] for row in by_category.json()} == {
        str(filed_here.id),
        str(filed_elsewhere.id),
    }

    # 4. When it is narrowed to another user's Account or Category, then
    #    each is not found, as a missing one is.
    theirs = await transaction_factory(other.user_id)
    their_category = await category_factory(other.user_id)
    foreign_account = await client.get(
        "/transactions",
        params={"account_id": str(theirs.account_id)},
        headers=user.headers,
    )
    foreign_category = await client.get(
        "/transactions",
        params={"category_id": str(their_category.id)},
        headers=user.headers,
    )
    assert foreign_account.status_code == 404, foreign_account.text
    assert foreign_account.json()["code"] == ErrorCode.ACCOUNT_NOT_FOUND
    assert foreign_category.status_code == 404, foreign_category.text
    assert foreign_category.json()["code"] == ErrorCode.CATEGORY_NOT_FOUND
