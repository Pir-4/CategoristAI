"""A Reimbursement on the Statistics page: its purchases on their own days,
and what its transfers have not accounted for yet as "not filed".

Whether a Reimbursement is settled is `settle`'s
(`tests/unit/test_settlement.py`).
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from httpx import AsyncClient

from app.api.dependencies import get_today
from app.core import TransactionType
from app.main import app
from tests.helpers import RegisteredUser, auto_test_name

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture(autouse=True)
def today(client: AsyncClient):
    """`client` clears the overrides when the test ends."""
    app.dependency_overrides[get_today] = lambda: date(2026, 5, 20)


async def _account(
    client: AsyncClient,
    user: RegisteredUser,
    start: str | None,
    currency: str = "GBP",
) -> dict:
    """An Account filed from that day, or, without one, from its first money."""
    response = await client.post(
        "/accounts",
        json={
            "name": auto_test_name(6),
            "institution": "revolut",
            "product": "Current",
            "currency": currency,
            "aliases": [],
            "filing_start": start,
        },
        headers=user.headers,
    )
    assert response.status_code in (200, 201), response.text
    return response.json()


async def _split(
    client: AsyncClient,
    user: RegisteredUser,
    transfers: list,
    purchases: list[tuple[str, str, UUID]],
) -> dict:
    """These transfers, paid back for purchases of (day, amount, Category)."""
    response = await client.post(
        "/reimbursements",
        json={
            "transfer_ids": [str(transfer.id) for transfer in transfers],
            "purchases": [
                {"date": day, "amount": amount, "category_id": str(category)}
                for day, amount, category in purchases
            ],
        },
        headers=user.headers,
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _spring(
    client: AsyncClient, user: RegisteredUser, currency: str = "GBP"
) -> dict:
    """March to May of the page: each Category's spending, all of it, and
    what is not filed, in and out."""
    response = await client.get(
        "/statistics", params={"currency": currency}, headers=user.headers
    )
    assert response.status_code == 200, response.text
    page = response.json()

    def months(line: dict) -> list[str | None]:
        return line["figures"][2:5]

    return {
        "in": months(page["not_filed"]["money_in"]),
        "out": months(page["not_filed"]["money_out"]),
        "spent": months(page["spending"]),
        **{
            row["category_id"]: months(row)
            for group in page["spending"]["groups"]
            for row in group["categories"]
        },
    }


async def test_purchases_count_on_their_days_and_the_rest_is_not_filed(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """A Reimbursed Purchase counts in its Category on its own date. The
    transfers count nowhere themselves: what they have not accounted for is
    "not filed" on the day of the earliest one, once for all of them."""
    # 1. Given a transfer in April that fell short, and one in May from an
    #    Account filed only since then that made up for it.
    user: RegisteredUser = await register_user()
    food = await category_factory(user.user_id)
    fun = await category_factory(user.user_id)
    transfers = [
        await transaction_factory(
            user.user_id,
            account_id=UUID((await _account(client, user, start))["id"]),
            amount=Decimal(amount),
            start_date=day,
            transaction_type=TransactionType.EXTERNAL_TRANSFER,
        )
        for start, amount, day in (
            ("2026-05-01", "-30.00", datetime(2026, 5, 5, 18, 0)),
            ("2026-03-05", "-100.00", datetime(2026, 4, 10, 9, 15)),
        )
    ]

    # 2. When they are split into a purchase in March and one in April, then
    #    each is in its month, and the rest is in the month of the first.
    split = await _split(
        client,
        user,
        transfers,
        [("2026-03-12", "50.00", food.id), ("2026-04-08", "64.00", fun.id)],
    )
    assert await _spring(client, user) == {
        str(food.id): ["50.00", "0.00", "0.00"],
        str(fun.id): ["0.00", "64.00", "0.00"],
        "spent": ["50.00", "64.00", "0.00"],
        "in": ["0.00", "0.00", "0.00"],
        "out": ["0.00", "16.00", "0.00"],
    }

    # 3. When the last purchase settles them, then nothing is left.
    response = await client.post(
        f"/reimbursements/{split['id']}/purchases",
        json={
            "date": "2026-05-02",
            "amount": "16.00",
            "category_id": str(food.id),
        },
        headers=user.headers,
    )
    assert response.status_code == 200, response.text
    assert await _spring(client, user) == {
        str(food.id): ["50.00", "0.00", "16.00"],
        str(fun.id): ["0.00", "64.00", "0.00"],
        "spent": ["50.00", "64.00", "16.00"],
        "in": ["0.00", "0.00", "0.00"],
        "out": ["0.00", "0.00", "0.00"],
    }


async def test_a_split_follows_the_account_of_its_earliest_transfer(
    client: AsyncClient, register_user, category_factory, transaction_factory
):
    """Its currency, and its Filing Start: what was bought before that is
    absent, as any purchase of that time is, and so is the rest of a split
    whose earliest transfer was made before it, though a later one was not."""
    # Given an Account in euros filed from 5 March, with a transfer on each
    # side of that day, and one in pounds.
    user: RegisteredUser = await register_user()
    food = await category_factory(user.user_id)
    await _account(client, user, "2026-03-01")
    account = await _account(client, user, "2026-03-05", currency="EUR")
    transfers = [
        await transaction_factory(
            user.user_id,
            account_id=UUID(account["id"]),
            amount=Decimal(amount),
            start_date=day,
            transaction_type=TransactionType.EXTERNAL_TRANSFER,
        )
        for amount, day in (
            ("-100.00", datetime(2026, 3, 4, 23, 59)),
            ("-30.00", datetime(2026, 3, 10, 9, 15)),
        )
    ]

    # When they are split into a purchase on each side, with 34.00 to go.
    await _split(
        client,
        user,
        transfers,
        [("2026-03-04", "64.00", food.id), ("2026-03-05", "32.00", food.id)],
    )

    # Then the purchase of the day itself is all that counts, in euros.
    for currency, spent in (("EUR", "32.00"), ("GBP", "0.00")):
        page = await _spring(client, user, currency)
        assert page["spent"] == [spent, "0.00", "0.00"]
        assert page["out"] == ["0.00", "0.00", "0.00"]


async def test_a_split_is_in_the_totals_and_the_pages_as_any_other_money(
    client: AsyncClient, register_user, transaction_factory
):
    """A purchase goes into the Kind of its Category and opens the pages from
    its own date; what is not accounted for yet makes the totals provisional.
    """
    # Given a transfer from an Account without a Filing Start, nothing else.
    user: RegisteredUser = await register_user()
    response = await client.post(
        "/categories",
        json={"name": auto_test_name(6), "kind": "savings"},
        headers=user.headers,
    )
    assert response.status_code in (200, 201), response.text
    broker = UUID(response.json()["id"])
    transfer = await transaction_factory(
        user.user_id,
        account_id=UUID((await _account(client, user, None))["id"]),
        amount=Decimal("-100.00"),
        start_date=datetime(2026, 4, 10, 9, 15),
        transaction_type=TransactionType.EXTERNAL_TRANSFER,
    )

    async def page() -> dict:
        response = await client.get("/statistics", headers=user.headers)
        assert response.status_code == 200, response.text
        return response.json()

    # When it is split into money put aside the year before, with 60.00 to go.
    split = await _split(
        client, user, [transfer], [("2025-12-30", "40.00", broker)]
    )
    statistics = await page()

    # Then the pages go back to that day, and this year's totals can change.
    assert statistics["period"]["previous"] == "2025-12-30"
    assert statistics["what_is_left"]["provisional"] is True

    # And the months that can be full begin with the transfer's all the same.
    response = await client.get("/statistics/comparison", headers=user.headers)
    assert response.status_code == 200, response.text
    comparison = response.json()
    assert [each["first"] for each in comparison["left_out"]] == ["2026-04-01"]

    # When the rest is put aside too, then it is savings, and nothing is open.
    response = await client.post(
        f"/reimbursements/{split['id']}/purchases",
        json={
            "date": "2026-04-08",
            "amount": "60.00",
            "category_id": str(broker),
        },
        headers=user.headers,
    )
    assert response.status_code == 200, response.text
    statistics = await page()
    assert statistics["savings"]["total"] == "60.00"
    assert statistics["spending"]["total"] == "0.00"
    assert statistics["what_is_left"]["provisional"] is False
