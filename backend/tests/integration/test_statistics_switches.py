"""What the User switched off on the Statistics page, through the API."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from httpx import AsyncClient

from app.api.dependencies import get_today
from app.main import app
from tests.helpers import RegisteredUser, auto_test_name

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture(autouse=True)
def today(client: AsyncClient):
    """`client` clears the overrides when the test ends."""
    app.dependency_overrides[get_today] = lambda: date(2026, 5, 20)


async def _create(
    client: AsyncClient, user: RegisteredUser, path: str, **body
) -> str:
    response = await client.post(path, json=body, headers=user.headers)
    assert response.status_code in (200, 201), response.text
    return response.json()["id"]


async def _account(client: AsyncClient, user: RegisteredUser) -> str:
    return await _create(
        client,
        user,
        "/accounts",
        name=auto_test_name(6),
        institution="revolut",
        product="Current",
        currency="GBP",
        aliases=[],
        filing_start="2026-03-01",
    )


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
    group = await _create(
        client, user, "/category-groups", name=auto_test_name(6)
    )
    rent, food = [
        await _create(
            client,
            user,
            "/categories",
            name=auto_test_name(6),
            group_id=group,
        )
        for _ in range(2)
    ]
    main, joint = [await _account(client, user) for _ in range(2)]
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
    theirs = await _create(client, other, "/categories", name="Theirs")
    their_account = await _account(client, other)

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
