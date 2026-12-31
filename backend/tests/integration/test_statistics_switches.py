"""What the User switched off on the Statistics page, through the API."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from tests.helpers import (
    RegisteredUser,
    auto_test_name,
    create,
    create_account,
    create_category,
)

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.usefixtures("today"),
]


async def _statistics(
    client: AsyncClient, user: RegisteredUser, **query: list[str]
) -> dict:
    response = await client.get(
        "/statistics", params=query, headers=user.headers
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_what_is_switched_off_is_in_no_figure(
    client: AsyncClient, register_user, transaction_factory
):
    """A Category leaves its row, its group and the total; an Account leaves
    those and what is not filed. An id that is not the User's, somebody
    else's or nobody's, changes nothing."""
    # Given two Categories in a group, and money in both and in none on each
    # of two Accounts. Every amount is another power of two.
    user: RegisteredUser = await register_user()
    group = await create(
        client, user, "/category-groups", name=auto_test_name(6)
    )
    rent, food = [
        str(await create_category(client, user, group_id=group["id"]))
        for _ in range(2)
    ]
    main, joint = [
        str(await create_account(client, user, filing_start="2026-03-01"))
        for _ in range(2)
    ]
    amount = 1
    for account in (main, joint):
        for category in (rent, food, None):
            await transaction_factory(
                user.user_id,
                account_id=UUID(account),
                amount=Decimal(-amount),
                start_date=datetime(2026, 3, 10, 9, 15),
                category_id=category and UUID(category),
            )
            amount *= 2
    other: RegisteredUser = await register_user()
    theirs = str(await create_category(client, other))
    their_account = str(await create_account(client, other))

    async def read(**hidden: list[str]) -> tuple:
        page = await _statistics(client, user, **hidden)
        # Hiding everything is not the same as having filed nothing.
        assert page["anything_filed"] is True
        return (
            {
                row["category_id"]: row["total"]
                for lines in page["spending"]["groups"]
                for row in lines["categories"]
            },
            [lines["total"] for lines in page["spending"]["groups"]],
            page["spending"]["total"],
            page["not_filed"]["money_out"]["total"],
        )

    # When nothing is switched off, or only what is not the User's.
    everything = ({rent: "9.00", food: "18.00"}, ["27.00"], "27.00", "36.00")
    assert await read() == everything
    assert everything == await read(
        hidden_category_id=[theirs, str(uuid4())],
        hidden_account_id=[their_account, str(uuid4())],
    )

    # When a Category, an Account and both are.
    assert await read(hidden_category_id=[rent]) == (
        {food: "18.00"},
        ["18.00"],
        "18.00",
        "36.00",
    )
    assert await read(hidden_account_id=[joint]) == (
        {rent: "1.00", food: "2.00"},
        ["3.00"],
        "3.00",
        "4.00",
    )
    assert await read(hidden_category_id=[rent], hidden_account_id=[joint]) == (
        {food: "2.00"},
        ["2.00"],
        "2.00",
        "4.00",
    )

    # When all of them are, then no figure is left.
    assert await read(
        hidden_category_id=[rent, food], hidden_account_id=[main, joint]
    ) == ({}, [], None, None)
