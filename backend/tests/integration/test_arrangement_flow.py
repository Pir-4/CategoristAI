"""The owner's own order of Accounts, Category Groups and Categories, end to
end: stored, listed, and kept apart from other users.

Where a moved row lands is `tests/unit/test_arrangement.py`.
"""

import pytest
from httpx import AsyncClient

from app.core import ErrorCode
from tests.helpers import RegisteredUser, error_envelope

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def names(client: AsyncClient, url: str, **params) -> list[str]:
    """What the list says, without the suite's prefix."""
    response = await client.get(url, params=params)
    assert response.status_code == 200, response.text
    return [row["name"].removeprefix("auto_test_") for row in response.json()]


async def create(client: AsyncClient, url: str, *of: str, **body) -> dict:
    """One row per name, by name."""
    made = {}
    for name in of:
        response = await client.post(
            url, json={"name": f"auto_test_{name}", **body}
        )
        assert response.status_code == 200, response.text
        made[name] = response.json()["id"]
    return made


async def put(client: AsyncClient, url: str, **place) -> None:
    response = await client.put(f"{url}/place", json=place)
    assert response.status_code == 204, response.text


async def test_accounts_stand_as_the_owner_put_them(
    auth_client: AsyncClient, account_factory
):
    """Until the owner moves one, the main Accounts come before the savings.
    The first move starts from that very order, and an Account added later
    stands last."""
    # 1. Given main Accounts and savings, created in no order.
    ids = {
        name: (
            await account_factory(name=f"auto_test_{name}", product=product)
        )["id"]
        for name, product in [
            ("d", "Current"),
            ("a", "Savings"),
            ("b", "Current"),
            ("c", "Savings"),
        ]
    }
    assert await names(auth_client, "/accounts") == ["b", "d", "a", "c"]

    # 2. When the last of the savings is put first, then nothing else moves.
    await put(auth_client, f"/accounts/{ids['c']}", before_id=ids["b"])
    assert await names(auth_client, "/accounts") == ["c", "b", "d", "a"]

    # 3. And one added after that is the last, though it is a main one.
    await account_factory(name="auto_test_0", product="Current")
    assert await names(auth_client, "/accounts") == ["c", "b", "d", "a", "0"]


async def test_groups_stand_as_the_owner_put_them(auth_client: AsyncClient):
    """By name until the owner moves one; one added later stands last."""
    ids = await create(auth_client, "/category-groups", "b", "a", "c")
    assert await names(auth_client, "/category-groups") == ["a", "b", "c"]

    await put(auth_client, f"/category-groups/{ids['c']}", before_id=ids["a"])
    await create(auth_client, "/category-groups", "0")

    listed = await names(auth_client, "/category-groups")
    assert listed == ["c", "a", "b", "0"]


async def test_categories_stand_as_the_owner_put_them_in_their_group(
    auth_client: AsyncClient,
):
    """A place is one within a group: a Category put into another group
    takes it there, and one that only changes its group stands last."""
    # 1. Given a group with three Categories, one of them archived, and two
    #    in none.
    group = (await create(auth_client, "/category-groups", "g"))["g"]
    inside = await create(
        auth_client, "/categories", "a", "b", "c", group_id=group
    )
    loose = await create(auth_client, "/categories", "x", "y")
    archived = await auth_client.patch(
        f"/categories/{inside['b']}", json={"is_active": False}
    )
    assert archived.status_code == 200, archived.text

    async def listed(group_id: str | None) -> list[str]:
        response = await auth_client.get(
            "/categories", params={"include_archived": "true"}
        )
        return [
            row["name"].removeprefix("auto_test_")
            for row in response.json()
            if row["group_id"] == group_id
        ]

    # 2. When one is moved within the group, then the archived one keeps its
    #    place among the rest.
    await put(
        auth_client,
        f"/categories/{inside['c']}",
        group_id=group,
        before_id=inside["a"],
    )
    assert await listed(group) == ["c", "a", "b"]

    # 3. When one in no group is put between them, then it joins the group.
    await put(
        auth_client,
        f"/categories/{loose['y']}",
        group_id=group,
        before_id=inside["a"],
    )
    assert await listed(group) == ["c", "y", "a", "b"]
    assert await listed(None) == ["x"]

    #    But a neighbour from another group is no place among those in none.
    elsewhere = await auth_client.put(
        f"/categories/{loose['x']}/place",
        json={"group_id": None, "before_id": inside["a"]},
    )
    assert elsewhere.status_code == 422, elsewhere.text
    assert elsewhere.json()["code"] == ErrorCode.PLACE_NOT_FOUND

    # 4. When one is only taken out of the group, then its old place, the
    #    first, does not follow it: it stands after a Category that has one.
    await put(
        auth_client,
        f"/categories/{loose['x']}",
        group_id=None,
        before_id=None,
    )
    taken_out = await auth_client.patch(
        f"/categories/{inside['c']}", json={"group_id": None}
    )
    assert taken_out.status_code == 200, taken_out.text
    assert await listed(None) == ["x", "c"]

    # 5. When the group is deleted, then its Categories follow, by name.
    deleted = await auth_client.delete(f"/category-groups/{group}")
    assert deleted.status_code == 204, deleted.text
    assert (await names(auth_client, "/categories"))[:1] == ["x"]
    assert await names(auth_client, "/categories", include_archived="true") == [
        "x",
        "a",
        "b",
        "c",
        "y",
    ]


async def test_another_users_row_is_neither_moved_nor_a_place(
    client: AsyncClient, register_user
):
    """Another user's row is missing in the path, and as a neighbour it is
    not in my list, whichever list it is."""
    # Given a row of each kind of another user's, and one of mine.
    account = {
        "institution": "revolut",
        "currency": "GBP",
        "product": "Current",
    }
    lists = {"/accounts": account, "/category-groups": {}, "/categories": {}}
    me: RegisteredUser = await register_user()
    other: RegisteredUser = await register_user()
    rows = {}
    for owner in (other, me):
        client.headers.update(owner.headers)
        rows[owner.login] = {
            url: (await create(client, url, "r", **body))["r"]
            for url, body in lists.items()
        }

    # When I move theirs, or put mine before it.
    answers = {}
    for url in lists:
        extra = {"group_id": None} if url == "/categories" else {}
        theirs, mine = rows[other.login][url], rows[me.login][url]
        moved = await client.put(
            f"{url}/{theirs}/place", json={"before_id": None, **extra}
        )
        before = await client.put(
            f"{url}/{mine}/place", json={"before_id": theirs, **extra}
        )
        answers[url] = [
            (each.status_code, error_envelope(each)["code"])
            for each in (moved, before)
        ]

    # Then the first is not found, and the second is no place.
    no_place = (422, ErrorCode.PLACE_NOT_FOUND)
    assert answers == {
        "/accounts": [(404, ErrorCode.ACCOUNT_NOT_FOUND), no_place],
        "/category-groups": [
            (404, ErrorCode.CATEGORY_GROUP_NOT_FOUND),
            no_place,
        ],
        "/categories": [(404, ErrorCode.CATEGORY_NOT_FOUND), no_place],
    }
