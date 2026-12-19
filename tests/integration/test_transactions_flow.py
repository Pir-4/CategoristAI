"""The /transactions endpoints end to end: ownership, category authorisation,
partial edits and the identity constraint.

Transactions and categories are seeded through the models (see the factories
in conftest): no endpoint creates either for a user other than the caller, and
"a row that is not yours" is the whole point of most of these cases. Failures
are pinned by their `code`, never by status alone.
"""

import pytest
from httpx import AsyncClient

from app.core import ErrorCode, TransactionStatus, TransactionType
from tests.helpers import RegisteredUser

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


# Which types may carry a Category, from GLOSSARY (Category) and the spec's
# user stories 17-24, not from the code: only money that crosses the edge of
# the tracked Accounts is filed. A new TransactionType fails with a KeyError
# here until somebody decides which side it is on.
FILEABLE = {
    TransactionType.EXPENSE: True,
    TransactionType.INCOME: True,
    TransactionType.REFUND: True,
    TransactionType.EXTERNAL_TRANSFER: True,
    TransactionType.INTERNAL_TRANSFER: False,
    TransactionType.OPENING_BALANCE: False,
    TransactionType.INTEREST: False,
}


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
