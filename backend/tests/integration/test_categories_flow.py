"""The /categories endpoints end to end: name uniqueness across archived
Categories, owner isolation, the archive lifecycle and the Category Kind. The
name cases live in `tests/test_data/category_cases.py`.

Every failure is pinned by its `code`, not by its status alone. The second
user is registered through the real endpoint and creates their own Category,
so "another user's Category" is genuinely another user's.
"""

import pytest
from httpx import AsyncClient

from app.core import CategoryKind, ErrorCode
from tests.helpers import RegisteredUser, auto_test_name, error_envelope
from tests.test_data.category_cases import NAME_CASES, NameCase, spelled

pytestmark = pytest.mark.asyncio(loop_scope="session")

UNKNOWN_ID = "00000000-0000-0000-0000-000000000000"


async def create_category(client: AsyncClient, **body) -> dict:
    payload = {"name": auto_test_name(6), **body}
    response = await client.post("/categories", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("case", NAME_CASES, ids=[c.id for c in NAME_CASES])
async def test_a_taken_category_name_is_refused_on_create_and_rename(
    auth_client: AsyncClient, case: NameCase
):
    """A name is unique per user across active and archived Categories,
    whatever its case and surrounding whitespace, decided by the database on
    both write paths.

    A clash is a coded 409, never a 500. When the holder is archived the
    409 has its own code and names the holder, so the client can offer to
    unarchive it instead of creating a twin. A Category renamed to another
    casing of its own name is renamed, the casing as written.
    """
    # Given a Category whose name is taken, active or archived.
    holder = await create_category(auth_client)
    if case.holder_archived:
        archived = await auth_client.patch(
            f"/categories/{holder['id']}", json={"is_active": False}
        )
        assert archived.status_code == 200, archived.text
    claim = spelled(holder["name"], case.spelling)

    # When the name is claimed, spelled as the case writes it.
    if case.operation == "create":
        response = await auth_client.post("/categories", json={"name": claim})
    else:
        target = (
            holder
            if case.operation == "rename_itself"
            else await create_category(auth_client)
        )
        response = await auth_client.patch(
            f"/categories/{target['id']}", json={"name": claim}
        )

    # Then it is refused, an archived holder named; or the name is stored
    # as written, without the surrounding whitespace.
    assert response.status_code == case.status, response.text
    body = response.json()
    if case.code is None:
        assert body["name"] == claim.strip()
    else:
        assert body["code"] == case.code
    if case.code is ErrorCode.CATEGORY_NAME_TAKEN_BY_ARCHIVED:
        assert body["details"]["archived_category_id"] == holder["id"]


async def test_another_users_category_is_invisible(
    client: AsyncClient, register_user
):
    """Another user's Category answers exactly as one that does not exist.

    A 403, or any difference from the missing case, would confirm that the
    id is real and make Categories enumerable. The list, archived ones
    included, never shows it either.
    """
    # Given a Category that belongs to another user.
    me: RegisteredUser = await register_user()
    other: RegisteredUser = await register_user()
    client.headers.update(other.headers)
    theirs = await create_category(client)
    client.headers.update(me.headers)

    # When I read it, rename it, and list mine; and read an id that is
    # nobody's.
    foreign_get = await client.get(f"/categories/{theirs['id']}")
    foreign_patch = await client.patch(
        f"/categories/{theirs['id']}", json={"name": auto_test_name(6)}
    )
    missing_get = await client.get(f"/categories/{UNKNOWN_ID}")
    listed = await client.get(
        "/categories", params={"include_archived": "true"}
    )

    # Then the foreign one is a 404 indistinguishable from the missing one,
    # but for the id each names,
    missing = error_envelope(missing_get)
    assert missing_get.status_code == 404, missing_get.text
    assert missing["code"] == ErrorCode.CATEGORY_NOT_FOUND
    for response in (foreign_get, foreign_patch):
        assert response.status_code == 404, response.text
        assert error_envelope(response) == {
            **missing,
            "details": {"category_id": theirs["id"]},
        }
    # and my list does not hold it.
    assert listed.status_code == 200, listed.text
    assert theirs["id"] not in {row["id"] for row in listed.json()}


async def test_archiving_hides_a_category_from_the_picker_until_unarchived(
    auth_client: AsyncClient,
):
    """The archive lifecycle and the partial-update contract.

    Archiving takes a Category out of the default list, which is what a
    client offers for picking, but keeps it reachable with
    `include_archived` so it can be brought back. A field left out of a
    PATCH stays as it is; an explicit `null` clears the description and
    leaves the name, which cannot be empty, as it is.
    """
    # 1. Given a Category with a description.
    category = await create_category(
        auth_client, description="auto_test description"
    )
    url = f"/categories/{category['id']}"

    async def listed_ids(**params) -> set[str]:
        response = await auth_client.get("/categories", params=params)
        assert response.status_code == 200, response.text
        return {row["id"] for row in response.json()}

    # 2. When it is archived, a PATCH that leaves the description out.
    archived = await auth_client.patch(url, json={"is_active": False})

    # 3. Then the description is kept, the picker no longer offers it, and
    #    the list including archived ones still does.
    assert archived.status_code == 200, archived.text
    assert archived.json()["description"] == "auto_test description"
    assert category["id"] not in await listed_ids()
    assert category["id"] in await listed_ids(include_archived="true")

    # 4. When it is unarchived, its description sent as null, and its name
    #    as null too - a name always holds a value, so null changes nothing.
    restored = await auth_client.patch(
        url, json={"is_active": True, "description": None, "name": None}
    )

    # 5. Then it is offered again, its name kept and its description gone.
    assert restored.status_code == 200, restored.text
    assert restored.json()["name"] == category["name"]
    assert restored.json()["description"] is None
    assert category["id"] in await listed_ids()


async def test_a_category_is_spending_unless_it_is_said_otherwise(
    auth_client: AsyncClient,
):
    """Statistics count a Category by its Kind, so there is always one: the
    common case asks for no thought, and a Kind that was chosen is stored.
    """
    # When one Category is created without a Kind and one with.
    unsaid = await create_category(auth_client)
    savings = await create_category(auth_client, kind="savings")

    # Then the list has the first as spending and the second as chosen.
    listed = await auth_client.get("/categories")
    assert listed.status_code == 200, listed.text
    kinds = {row["id"]: row["kind"] for row in listed.json()}
    assert kinds == {
        unsaid["id"]: CategoryKind.SPENDING,
        savings["id"]: CategoryKind.SAVINGS,
    }


async def test_changing_the_kind_of_an_archived_category_refiles_nothing(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """A wrong first choice costs nothing, however late it is noticed: the
    Kind changes on an archived Category too, which stays archived, and what
    is filed under it is untouched.
    """
    # Given an archived Category with a Transaction filed under it. The
    # factory names no Kind, so this one has the database's default, as every
    # Category from before there were Kinds.
    user: RegisteredUser = await register_user()
    client.headers.update(user.headers)
    category = await category_factory(user.user_id)
    transaction = await transaction_factory(user.user_id)
    category_url = f"/categories/{category.id}"
    transaction_url = f"/transactions/{transaction.id}"
    filed = await client.patch(
        transaction_url, json={"category_id": str(category.id)}
    )
    assert filed.status_code == 200, filed.text
    archived = await client.patch(category_url, json={"is_active": False})
    assert archived.status_code == 200, archived.text
    assert archived.json()["kind"] == CategoryKind.SPENDING

    # When its Kind is changed.
    changed = await client.patch(category_url, json={"kind": "income"})

    # Then nothing else about it is, and the Transaction is as it was.
    assert changed.status_code == 200, changed.text
    assert changed.json() == {**archived.json(), "kind": CategoryKind.INCOME}
    listed = await client.get("/transactions")
    assert listed.status_code == 200, listed.text
    assert listed.json() == [filed.json()]
