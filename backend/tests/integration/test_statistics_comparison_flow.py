"""How far the data goes and what differs from usual, through the API.

Which months are full and what differs is decided in
`tests/unit/test_statistics_comparison.py`.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_today
from app.core import BatchStatus, TransactionType
from app.main import app
from app.models import Reconciliation, UploadBatch
from tests.helpers import RegisteredUser, auto_test_name

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture(autouse=True)
def today(client: AsyncClient):
    """`client` clears the overrides when the test ends."""
    app.dependency_overrides[get_today] = lambda: date(2026, 5, 20)


async def _create(
    client: AsyncClient, user: RegisteredUser, path: str, **body
) -> UUID:
    response = await client.post(path, json=body, headers=user.headers)
    assert response.status_code in (200, 201), response.text
    return UUID(response.json()["id"])


async def _account(
    client: AsyncClient, user: RegisteredUser, name: str, start: str | None
) -> UUID:
    return await _create(
        client,
        user,
        "/accounts",
        name=name,
        institution="revolut",
        product="Current",
        currency="GBP",
        aliases=[],
        filing_start=start,
    )


async def _reconcile(
    session: AsyncSession, account_id: UUID, through: datetime
) -> None:
    """A statement confirmed at a time of its own: `now()` stands still in the
    one transaction a test is, so two would tie."""
    batch = UploadBatch(account_id=account_id, status=BatchStatus.CONFIRMED)
    session.add(batch)
    await session.flush()
    zero = Decimal("0.00")
    session.add(
        Reconciliation(
            account_id=account_id,
            batch_id=batch.id,
            computed_booked=zero,
            computed_available=zero,
            reported_available=zero,
            available_difference=zero,
            reconciled_through=through,
            confirmed_at=through.replace(tzinfo=UTC),
        )
    )
    await session.flush()


async def _read(
    client: AsyncClient, user: RegisteredUser, path: str, **query
) -> dict:
    response = await client.get(path, params=query, headers=user.headers)
    assert response.status_code == 200, response.text
    return response.json()


async def test_a_month_is_compared_with_the_switches_of_the_page(
    client: AsyncClient,
    session: AsyncSession,
    register_user,
    transaction_factory,
):
    """The comparison is made of the same money as the table, without what is
    switched off, and says the same of how far the data goes."""
    # Given an Account filed from January and one from February, the first
    # reconciled twice, and somebody else's money.
    user: RegisteredUser = await register_user()
    joint_name, food_name, salary_name = [auto_test_name(6) for _ in range(3)]
    everyday = await _account(client, user, auto_test_name(6), "2026-01-01")
    joint = await _account(client, user, joint_name, "2026-02-02")
    food = await _create(client, user, "/categories", name=food_name)
    salary = await _create(
        client, user, "/categories", name=salary_name, kind="income"
    )
    await _reconcile(session, everyday, datetime(2026, 5, 14, 9, 15))
    await _reconcile(session, everyday, datetime(2026, 4, 2, 9, 15))
    await _reconcile(session, joint, datetime(2026, 5, 10, 9, 15))
    for owner, account, category, amount, day in (
        (user, everyday, food, "-10.00", datetime(2026, 4, 10, 23, 59)),
        (user, everyday, food, "-99.00", datetime(2026, 4, 11)),
        (user, everyday, food, "-12.50", datetime(2026, 5, 10, 9, 15)),
        (user, joint, salary, "80.00", datetime(2026, 5, 9, 9, 15)),
        (user, joint, None, "-5.00", datetime(2026, 3, 9, 9, 15)),
        (await register_user(), None, None, "-7.00", datetime(2026, 5, 9)),
    ):
        await transaction_factory(
            owner.user_id,
            account_id=account,
            category_id=category,
            amount=Decimal(amount),
            start_date=day,
        )

    # When the current month is compared, then it is with April, through the
    # day the Account that is behind goes to.
    behind = [{"account_id": str(joint), "name": joint_name}]
    page = await _read(client, user, "/statistics")
    assert page["data_through"] == {"day": "2026-05-10", "behind": behind}
    april = {"first": "2026-04-01", "last": "2026-04-30"}
    foods = {"amount": "12.50", "usual": "10.00", "difference": "2.50"}
    assert await _read(client, user, "/statistics/comparison") == {
        "month": {"first": "2026-05-01", "last": "2026-05-31"},
        "currency": "GBP",
        "compared_to": "previous_month",
        "waits_for_data": False,
        "compared_with": [april],
        "through": "2026-05-10",
        "full_months": [april],
        "left_out": [
            {
                "first": f"2026-0{month}-01",
                "last": last,
                "reason": reason,
                "accounts": behind,
            }
            for month, last, reason in (
                (1, "2026-01-31", "filed_from_later"),
                (2, "2026-02-28", "filed_from_later"),
                (3, "2026-03-31", "not_filed"),
            )
        ],
        "spending": foods,
        "pace": [
            {
                "day": f"2026-05-{day:02}",
                "spent": "12.50" if day == 10 else "0.00",
                "usual": "10.00" if day == 10 else "0.00",
            }
            for day in range(1, 11)
        ],
        "changes": [
            {
                "category_id": str(salary),
                "name": salary_name,
                "kind": "income",
                "amount": "80.00",
                "usual": "0.00",
                "difference": "80.00",
            },
            {
                "category_id": str(food),
                "name": food_name,
                "kind": "spending",
                **foods,
            },
        ],
    }

    # When the Account that is behind is switched off, then nothing waits for
    # it, and there is a Typical Month.
    hidden = {"hidden_account_id": str(joint)}
    page = await _read(client, user, "/statistics", **hidden)
    assert page["data_through"] == {"day": "2026-05-14", "behind": []}
    typical = await _read(client, user, "/statistics/comparison", **hidden)
    assert typical["compared_to"] == "typical_month"
    assert typical["through"] == "2026-05-14"
    assert [each["name"] for each in typical["changes"]] == [food_name]

    # When the Category is too, for a month that is over, then none is left.
    april_alone = await _read(
        client,
        user,
        "/statistics/comparison",
        day="2026-04-15",
        hidden_category_id=str(food),
        **hidden,
    )
    assert april_alone["month"] == april
    assert april_alone["spending"]["amount"] == "0.00"
    assert april_alone["changes"] == []

    # When a payment of April covers it and May, then "spread" each month has
    # half of it, and "as paid" May has none.
    rent = await transaction_factory(
        user.user_id,
        account_id=everyday,
        category_id=food,
        amount=Decimal("-620.00"),
        start_date=datetime(2026, 4, 20, 9, 15),
    )
    response = await client.patch(
        f"/transactions/{rent.id}",
        json={"spread": {"months": 2}},
        headers=user.headers,
    )
    assert response.status_code == 200, response.text
    for query, spent in (({}, "12.50"), ({"spread": "true"}, "112.50")):
        compared = await _read(client, user, "/statistics/comparison", **query)
        assert compared["spending"]["amount"] == spent


async def test_who_has_something_to_file_is_told_by_the_rows(
    client: AsyncClient,
    session: AsyncSession,
    register_user,
    transaction_factory,
):
    """A vault, with interest and transfers between the owner's Accounts, is
    waited for by nobody, whatever it is called. An Account whose statements
    end before its Filing Start is: money of the days since is still to come.
    """
    # Given an Account up to date, a vault long behind, and an Account filed
    # from May with its statements ending in April.
    user: RegisteredUser = await register_user()
    new = auto_test_name(6)
    for name, type_, day, start in (
        (
            auto_test_name(6),
            TransactionType.EXPENSE,
            datetime(2026, 5, 9),
            None,
        ),
        (
            auto_test_name(6),
            TransactionType.INTEREST,
            datetime(2026, 2, 9),
            None,
        ),
        (new, TransactionType.EXPENSE, datetime(2026, 4, 9), "2026-05-01"),
    ):
        account = await _account(client, user, name, start)
        await transaction_factory(
            user.user_id,
            account_id=account,
            transaction_type=type_,
            start_date=day,
        )
        await transaction_factory(
            user.user_id,
            account_id=account,
            transaction_type=TransactionType.INTERNAL_TRANSFER,
            start_date=day,
        )
        await _reconcile(session, account, day)

    # Then the data goes through the last day of the latter.
    through = (await _read(client, user, "/statistics"))["data_through"]
    assert through["day"] == "2026-04-09"
    assert [each["name"] for each in through["behind"]] == [new]
