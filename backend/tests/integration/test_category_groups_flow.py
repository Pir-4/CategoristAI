"""The /category-groups endpoints end to end, and the group of a Category
(GLOSSARY: Category Group): unique names, owner isolation, and what a deleted
group leaves behind.

Every failure is pinned by its `code`, not by its status alone.
"""

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ErrorCode
from tests.helpers import RegisteredUser, auto_test_name, error_envelope

pytestmark = pytest.mark.asyncio(loop_scope="session")

UNKNOWN_ID = "00000000-0000-0000-0000-000000000000"


async def create_group(client: AsyncClient, name: str | None = None) -> dict:
    response = await client.post(
        "/category-groups", json={"name": name or auto_test_name(6)}
    )
    assert response.status_code == 200, response.text
    return response.json()


async def create_category(client: AsyncClient, **body) -> dict:
    payload = {"name": auto_test_name(6), **body}
    response = await client.post("/categories", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


async def test_a_group_name_is_taken_whatever_its_case_and_spaces(
    auth_client: AsyncClient,
):
    """A name is unique per user regardless of case and surrounding spaces,
    decided by the database on both write paths.

    A clash is a coded 409, never a 500. A group renamed to another casing of
    its own name is renamed: it does not clash with itself.
    """
    # Given two groups.
    holder = await create_group(auth_client)
    other = await create_group(auth_client)
    claim = {"name": f"  {holder['name'].upper()} "}

    # When the name of the first is claimed in another spelling.
    created = await auth_client.post("/category-groups", json=claim)
    renamed = await auth_client.patch(
        f"/category-groups/{other['id']}", json=claim
    )
    itself = await auth_client.patch(
        f"/category-groups/{holder['id']}", json=claim
    )

    # Then a new group and the second one are refused it,
    taken = ErrorCode.CATEGORY_GROUP_NAME_ALREADY_TAKEN
    for refused in (created, renamed):
        assert refused.status_code == 409, refused.text
        assert refused.json()["code"] == taken
    # and the first takes it, without the spaces.
    assert itself.status_code == 200, itself.text
    assert itself.json()["name"] == holder["name"].upper()


async def test_another_users_group_reads_as_missing(
    client: AsyncClient, register_user
):
    """Another user's group answers exactly as one that does not exist: in
    the path a 404, in the body of a Category a 422. The database alone would
    accept it: a foreign key only asserts that the group exists somewhere.
    """
    # Given a group of another user, and a Category and a group of mine. Mine
    # has the same name: a name is taken per user.
    me: RegisteredUser = await register_user()
    other: RegisteredUser = await register_user()
    client.headers.update(other.headers)
    theirs = await create_group(client)
    client.headers.update(me.headers)
    mine = await create_group(client, theirs["name"])
    category = await create_category(client, group_id=mine["id"])

    async def attempts(group_id: str) -> dict[str, tuple[int, dict]]:
        """Each way to name a group, by what it answers."""
        name = {"name": auto_test_name(6)}
        url = f"/category-groups/{group_id}"
        reference = {"group_id": group_id}
        responses = {
            "rename": await client.patch(url, json=name),
            "delete": await client.delete(url),
            "create_in": await client.post(
                "/categories", json=name | reference
            ),
            "move_to": await client.patch(
                f"/categories/{category['id']}", json=reference
            ),
        }
        return {
            way: (each.status_code, error_envelope(each))
            for way, each in responses.items()
        }

    # When I name it, and one that is nobody's, in every way there is.
    foreign = await attempts(theirs["id"])
    missing = await attempts(UNKNOWN_ID)

    # Then both are missing, told apart only by the id each names,
    in_path = (404, ErrorCode.CATEGORY_GROUP_NOT_FOUND)
    in_body = (422, ErrorCode.CATEGORY_GROUP_REFERENCE_NOT_FOUND)
    assert {
        way: (status, body["code"]) for way, (status, body) in missing.items()
    } == {
        "rename": in_path,
        "delete": in_path,
        "create_in": in_body,
        "move_to": in_body,
    }
    for way, (status, body) in foreign.items():
        assert (status, body) == (
            missing[way][0],
            {**missing[way][1], "details": {"group_id": theirs["id"]}},
        )
    # my list does not hold it, and my Category is where it was.
    listed = await client.get("/category-groups")
    assert [row["id"] for row in listed.json()] == [mine["id"]]
    kept = await client.get(f"/categories/{category['id']}")
    assert kept.json()["group_id"] == mine["id"]


async def test_a_category_is_put_into_a_group_moved_and_taken_out(
    auth_client: AsyncClient,
):
    """A group is optional, one at a time, and part of the partial-update
    contract: left out of a PATCH it stays, an explicit `null` clears it."""
    # 1. Given two groups, made in the reverse of their order by name, and a
    #    Category in none.
    work = await create_group(auth_client, "auto_test Work")
    essential = await create_group(auth_client, "auto_test essential")
    category = await create_category(auth_client)
    assert category["group_id"] is None

    async def group_after(**change) -> str | None:
        response = await auth_client.patch(
            f"/categories/{category['id']}", json=change
        )
        assert response.status_code == 200, response.text
        return response.json()["group_id"]

    # 2. When it is put into one, renamed, moved and taken out, then it is
    #    where the last of these that named a group left it.
    assert await group_after(group_id=work["id"]) == work["id"]
    assert await group_after(name=auto_test_name(6)) == work["id"]
    assert await group_after(group_id=essential["id"]) == essential["id"]
    assert await group_after(group_id=None) is None

    # 3. And the groups, now empty, are still listed, by name.
    listed = await auth_client.get("/category-groups")
    assert [row["id"] for row in listed.json()] == [essential["id"], work["id"]]


async def test_a_deleted_group_leaves_its_categories_and_what_is_filed_there(
    client: AsyncClient,
    session: AsyncSession,
    register_user,
    transaction_factory,
):
    """Only the heading is lost: the Category stays, without a group, and so
    does everything filed under it."""
    # Given a Transaction filed under a Category that is in a group.
    me: RegisteredUser = await register_user()
    client.headers.update(me.headers)
    group = await create_group(client)
    category = await create_category(client, group_id=group["id"])
    transaction = await transaction_factory(me.user_id)
    filed = await client.patch(
        f"/transactions/{transaction.id}", json={"category_id": category["id"]}
    )
    assert filed.status_code == 200, filed.text

    # When the group is deleted.
    deleted = await client.delete(f"/category-groups/{group['id']}")
    assert deleted.status_code == 204, deleted.text
    # The database emptied the reference. The app reads each request in a
    # session of its own; this one is shared, and must forget what it read.
    session.expire_all()

    # Then the group is gone, and the Category and its Transaction are not.
    groups = await client.get("/category-groups")
    assert groups.json() == []
    kept = await client.get(f"/categories/{category['id']}")
    assert kept.json() == {**category, "group_id": None}
    under_it = await client.get(
        "/transactions", params={"category_id": category["id"]}
    )
    assert [row["id"] for row in under_it.json()] == [str(transaction.id)]
