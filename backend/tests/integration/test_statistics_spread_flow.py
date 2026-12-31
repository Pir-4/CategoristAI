"""Payments that cover several months on the Statistics page, "as paid" and
"spread", through the API.

What the parts are and which of them count is decided in
`tests/unit/test_statistics_spread.py`.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from httpx import AsyncClient

from app.api.dependencies import get_today
from app.core import BatchStatus
from app.main import app
from tests.helpers import RegisteredUser, auto_test_name

pytestmark = pytest.mark.asyncio(loop_scope="session")

SPREAD = {"spread": "true"}


@pytest.fixture(autouse=True)
def today(client: AsyncClient):
    """`client` clears the overrides when the test ends."""
    app.dependency_overrides[get_today] = lambda: date(2026, 5, 20)


async def _request(
    client: AsyncClient, user: RegisteredUser, method: str, path: str, **parts
) -> Any:
    response = await client.request(method, path, headers=user.headers, **parts)
    assert response.status_code in (200, 201), response.text
    return response.json()


async def test_a_payment_counts_as_paid_or_by_the_months_it_covers(
    client: AsyncClient, register_user, transaction_factory
):
    """All of it on the day it was paid unless asked, and not at all when that
    is before the Filing Start. Spread, each month has its part, the fee
    divided too, and the list under a figure says which payment it is of.
    Without the mark all is as it was."""
    # Given an Account filed from March, a year's rent paid in January, three
    # months of insurance paid in April, and a Draft with such a payment too.
    user: RegisteredUser = await register_user()
    account = await _request(
        client,
        user,
        "POST",
        "/accounts",
        json={
            "name": auto_test_name(6),
            "institution": "revolut",
            "product": "Current",
            "currency": "GBP",
            "aliases": [],
            "filing_start": "2026-03-01",
        },
    )
    home = await _request(
        client, user, "POST", "/categories", json={"name": auto_test_name(6)}
    )
    payments = {}
    for name, amount, fee, day, months, status in (
        ("rent", "-1199.00", "1.00", datetime(2026, 1, 10, 9, 15), 12, None),
        ("insurance", "-90.00", "0.00", datetime(2026, 4, 10, 9, 15), 3, None),
        (
            "draft",
            "-7.00",
            "0.00",
            datetime(2026, 1, 12, 9, 15),
            6,
            BatchStatus.DRAFT,
        ),
    ):
        payment = await transaction_factory(
            user.user_id,
            account_id=UUID(account["id"]),
            amount=Decimal(amount),
            fee=Decimal(fee),
            start_date=day,
            category_id=UUID(home["id"]),
            batch_status=status,
        )
        payments[name] = str(payment.id)
        await _request(
            client,
            user,
            "PATCH",
            f"/transactions/{payment.id}",
            json={"spread": {"months": months}},
        )

    async def spending(**query) -> list[str | None]:
        page = await _request(client, user, "GET", "/statistics", params=query)
        return page["spending"]["figures"][:5]

    async def behind_april(**query) -> list[tuple]:
        entries = await _request(
            client,
            user,
            "GET",
            "/statistics/entries",
            params={
                "row": "category",
                "category_id": home["id"],
                "first": "2026-04-01",
                "last": "2026-04-30",
                **query,
            },
        )
        return [
            (
                each["transaction"]["id"],
                each["kind"],
                each["day"],
                each["amount"],
                each["whole"],
            )
            for each in entries
        ]

    # When the page is read as it comes, then they are in the month they were
    # paid in.
    as_paid = [None, None, "0.00", "90.00", "0.00"]
    assert await spending() == as_paid
    assert await behind_april() == [
        (payments["insurance"], "transaction", "2026-04-10", "90.00", None)
    ]

    # When it is read "spread", then each month has its part: of May, 20 days
    # of 3.22 and as many of 0.96.
    assert await spending(**SPREAD) == [
        None,
        None,
        "100.00",
        "130.00",
        "83.60",
    ]
    # And a payment is listed once, with all of it beside what falls here.
    assert await behind_april(**SPREAD) == [
        (payments["insurance"], "part", "2026-04-30", "30.00", "90.00"),
        (payments["rent"], "part", "2026-04-30", "100.00", "1200.00"),
    ]

    # When nothing covers several months any more, then neither reading does.
    for name in ("rent", "insurance"):
        await _request(
            client,
            user,
            "PATCH",
            f"/transactions/{payments[name]}",
            json={"spread": None},
        )
    assert await spending() == as_paid
    assert await spending(**SPREAD) == as_paid
