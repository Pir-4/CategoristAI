"""The Statistics page through the API: which money counts, and whose.

What the figures then add up to is the calculator's
(`tests/unit/test_statistics_calculator.py`).
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_today
from app.core import BankState, BatchStatus, TransactionType
from app.main import app
from app.models import Reimbursement
from tests.helpers import RegisteredUser, auto_test_name

pytestmark = pytest.mark.asyncio(loop_scope="session")

DAY = datetime(2026, 3, 10, 9, 15)


@pytest.fixture(autouse=True)
def today(client: AsyncClient):
    """`client` clears the overrides when the test ends."""
    app.dependency_overrides[get_today] = lambda: date(2026, 5, 20)


async def _create(
    client: AsyncClient, user: RegisteredUser, path: str, **body
) -> dict:
    response = await client.post(path, json=body, headers=user.headers)
    assert response.status_code in (200, 201), response.text
    return response.json()


async def _account(client: AsyncClient, user: RegisteredUser, **body) -> dict:
    return await _create(
        client,
        user,
        "/accounts",
        **{
            "name": auto_test_name(6),
            "institution": "revolut",
            "product": "Current",
            "currency": "GBP",
            "aliases": [],
            **body,
        },
    )


async def _statistics(
    client: AsyncClient, user: RegisteredUser, **query: str
) -> dict:
    response = await client.get(
        "/statistics", params=query, headers=user.headers
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_only_confirmed_money_since_the_filing_start_counts(
    client: AsyncClient,
    session: AsyncSession,
    register_user,
    transaction_factory,
):
    """The rule of what counts, filed and not filed alike: the confirmed
    history, pending payments included and reverted ones not, by the Purchase
    Day, with the fee, and no Internal Transfer.

    Every amount is another power of two, so a wrong total names the row.
    """
    # Given an Account filed from 5 March.
    user: RegisteredUser = await register_user()
    account = await _account(client, user, filing_start="2026-03-05")
    food = await _create(client, user, "/categories", name=auto_test_name(6))
    split = Reimbursement(user_id=user.user_id)
    session.add(split)
    await session.flush()

    async def add(amount: str, category: str | None, **shape):
        return await transaction_factory(
            user.user_id,
            account_id=UUID(account["id"]),
            amount=Decimal(amount),
            category_id=category and UUID(category),
            **{"start_date": DAY, **shape},
        )

    for category in (food["id"], None):
        # These count: 1 + 2 + 4 + 0.50 + 8 = 15.50.
        # The first is booked in another month.
        await add(
            "-1.00",
            category,
            batch_status=BatchStatus.CONFIRMED,
            completed_date=datetime(2026, 4, 2, 6, 10),
        )
        await add(
            "-2.00",
            category,
            bank_state=BankState.PENDING,
            transaction_type=TransactionType.EXTERNAL_TRANSFER,
        )
        await add("-4.00", category, fee=Decimal("0.50"))
        await add("-8.00", category, start_date=datetime(2026, 3, 5))
        # These do not.
        await add("-16.00", category, bank_state=BankState.REVERTED)
        await add(
            "-32.00",
            category,
            start_date=datetime(2026, 3, 4, 23, 59),
            completed_date=datetime(2026, 3, 6, 6, 10),
        )
    await add(
        "-64.00", None, transaction_type=TransactionType.INTERNAL_TRANSFER
    )
    # A transfer in a Reimbursement is counted nowhere until ticket 03.
    grouped = await add(
        "-128.00", None, transaction_type=TransactionType.EXTERNAL_TRANSFER
    )
    grouped.reimbursement_id = split.id
    await session.flush()
    # One Draft at most: its two rows come apart from the loop.
    draft = await add("-256.00", food["id"], batch_status=BatchStatus.DRAFT)
    unfiled = await add("-512.00", None)
    unfiled.batch_id = draft.batch_id
    await session.flush()

    # When the page is read, then the filed ones are in their Category, and
    # those without one are apart.
    page = await _statistics(client, user)
    [group] = page["spending"]["groups"]
    [row] = group["categories"]
    assert (row["category_id"], row["name"]) == (food["id"], food["name"])
    assert row["figures"] == [None, None, "15.50", "0.00", "0.00"] + [None] * 7
    assert page["spending"]["total"] == "15.50"
    assert page["not_filed"]["money_out"]["total"] == "15.50"
    assert page["not_filed"]["money_in"]["total"] == "0.00"
    # And the columns say their days, and which of them have data.
    assert page["period"]["first"] == "2026-01-01"
    assert page["period"]["last"] == "2026-12-31"
    assert page["columns"][1:3] == [
        {"first": "2026-02-01", "last": "2026-02-28", "has_data": False},
        {"first": "2026-03-01", "last": "2026-03-31", "has_data": True},
    ]


async def test_archiving_and_closing_do_not_change_the_past(
    client: AsyncClient, register_user, transaction_factory
):
    """A Category archived and an Account closed since keep their figures."""
    # Given a purchase, filed.
    user: RegisteredUser = await register_user()
    account = await _account(client, user)
    food = await _create(client, user, "/categories", name=auto_test_name(6))
    await transaction_factory(
        user.user_id,
        account_id=UUID(account["id"]),
        amount=Decimal("-5.00"),
        start_date=DAY,
        category_id=UUID(food["id"]),
    )
    before = await _statistics(client, user)

    # When its Category is archived and its Account closed.
    for path in (f"/categories/{food['id']}", f"/accounts/{account['id']}"):
        response = await client.patch(
            path, json={"is_active": False}, headers=user.headers
        )
        assert response.status_code == 200, response.text

    # Then the page says what it did.
    assert before["spending"]["total"] == "5.00"
    assert await _statistics(client, user) == before


async def test_currencies_are_never_added(
    client: AsyncClient, register_user, transaction_factory
):
    """One currency at a time: the first Account's until another is asked
    for. One the User has no Account in is no choice, so an old bookmark
    shows the first again."""
    # Given a purchase in pounds and one in euros.
    user: RegisteredUser = await register_user()
    food = await _create(client, user, "/categories", name=auto_test_name(6))
    # Named, as unplaced Accounts are listed by name.
    for name, currency, amount in (
        ("A", "GBP", "-5.00"),
        ("B", "EUR", "-7.00"),
    ):
        account = await _account(client, user, name=name, currency=currency)
        await transaction_factory(
            user.user_id,
            account_id=UUID(account["id"]),
            amount=Decimal(amount),
            start_date=DAY,
            category_id=UUID(food["id"]),
        )

    # When the page is read with and without a choice, then it has one of them.
    for query, currency, total in (
        ({}, "GBP", "5.00"),
        ({"currency": "EUR"}, "EUR", "7.00"),
        ({"currency": "USD"}, "GBP", "5.00"),
    ):
        page = await _statistics(client, user, **query)
        assert page["currency"] == currency
        assert page["spending"]["total"] == total
        assert page["currencies"] == ["GBP", "EUR"]


async def test_nothing_filed_is_said_and_nobody_elses_money_is_seen(
    client: AsyncClient, register_user, transaction_factory
):
    """Until something is filed the page has nothing to show, and says so,
    whatever another User has."""
    # Given another User with a purchase filed.
    other: RegisteredUser = await register_user()
    account = await _account(client, other)
    food = await _create(client, other, "/categories", name=auto_test_name(6))
    await transaction_factory(
        other.user_id,
        account_id=UUID(account["id"]),
        amount=Decimal("-5.00"),
        start_date=DAY,
        category_id=UUID(food["id"]),
    )
    assert (await _statistics(client, other))["anything_filed"] is True

    # When a User without an Account reads the page, then there is nothing.
    user: RegisteredUser = await register_user()
    page = await _statistics(client, user)
    assert page["currency"] is None
    assert page["anything_filed"] is False
    assert page["spending"] == {
        "figures": [None] * 12,
        "total": None,
        "groups": [],
    }

    # And with an unfiled purchase of their own, still nothing is filed.
    mine = await _account(client, user)
    await transaction_factory(
        user.user_id,
        account_id=UUID(mine["id"]),
        amount=Decimal("-3.00"),
        start_date=DAY,
    )
    page = await _statistics(client, user)
    assert page["anything_filed"] is False
    assert page["not_filed"]["money_out"]["total"] == "3.00"
