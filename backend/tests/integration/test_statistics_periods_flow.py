"""The scale and the day of the Statistics page through the API.

Which columns they give and where the pages end is decided in
`tests/unit/test_statistics_periods.py`.
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from httpx import AsyncClient

from app.api.dependencies import get_today
from app.core import ErrorCode
from app.main import app
from tests.helpers import RegisteredUser, auto_test_name

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_a_month_is_read_by_weeks_with_the_days_beside_it(
    client: AsyncClient, register_user, transaction_factory
):
    """The scale and the day asked for reach the figures, and the answer says
    what the page needs to go on: its period, its columns, the days before and
    after. The pages end where the earliest Filing Start of any Account is, one
    in another currency included."""
    # Given Accounts in pounds and in euros, the second filed from earlier,
    # and a purchase in April, on a day in May.
    app.dependency_overrides[get_today] = lambda: date(2026, 5, 20)
    user: RegisteredUser = await register_user()
    ids = []
    for name, currency, start in (
        ("A", "GBP", "2026-04-08"),
        ("B", "EUR", "2026-03-17"),
    ):
        response = await client.post(
            "/accounts",
            json={
                "name": name,
                "institution": "revolut",
                "product": "Current",
                "currency": currency,
                "aliases": [],
                "filing_start": start,
            },
            headers=user.headers,
        )
        assert response.is_success, response.text
        ids.append(UUID(response.json()["id"]))
    response = await client.post(
        "/categories", json={"name": auto_test_name(6)}, headers=user.headers
    )
    await transaction_factory(
        user.user_id,
        account_id=ids[0],
        amount=Decimal("-5.00"),
        start_date=datetime(2026, 4, 14, 9, 15),
        category_id=UUID(response.json()["id"]),
    )

    # When April is read, then it is by weeks, and leads both ways.
    response = await client.get(
        "/statistics",
        params={"scale": "month", "day": "2026-04-30"},
        headers=user.headers,
    )
    assert response.status_code == 200, response.text
    page = response.json()
    assert page["period"] == {
        "first": "2026-04-01",
        "last": "2026-04-30",
        "scale": "month",
        "previous": "2026-03-17",
        "next": "2026-05-01",
    }
    assert page["columns"][:2] == [
        {"first": "2026-04-01", "last": "2026-04-05", "has_data": False},
        {"first": "2026-04-06", "last": "2026-04-12", "has_data": True},
    ]
    assert page["spending"]["figures"] == [None, "0.00", "5.00", "0.00", "0.00"]

    # When only a scale is asked for, then it is the current period.
    response = await client.get(
        "/statistics", params={"scale": "week"}, headers=user.headers
    )
    period = response.json()["period"]
    assert (period["first"], period["next"]) == ("2026-05-18", None)


@pytest.mark.parametrize("path", ["/statistics", "/statistics/comparison"])
@pytest.mark.parametrize("day", ["0001-01-05", "2100-01-01"])
async def test_a_day_of_a_year_nobody_means_is_refused(
    client: AsyncClient, register_user, path: str, day: str
):
    """Regression: January of the year 1 has no month before it to be compared
    with, and asking for it was answered with a 500."""
    # Given a User.
    user: RegisteredUser = await register_user()

    # When an address with a slip in the year is opened.
    response = await client.get(path, params={"day": day}, headers=user.headers)

    # Then the day is refused by name.
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == ErrorCode.REQUEST_VALIDATION_FAILED
    assert [each["loc"] for each in body["details"]["errors"]] == [
        ["query", "day"]
    ]
