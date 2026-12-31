"""What is behind a figure of the Statistics page, through the API: the two
endpoints together, as what one lists has to add up to what the other says.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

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


async def _create(
    client: AsyncClient, user: RegisteredUser, path: str, **body
) -> dict:
    response = await client.post(path, json=body, headers=user.headers)
    assert response.status_code in (200, 201), response.text
    return response.json()


async def _account(client: AsyncClient, user: RegisteredUser, **body) -> UUID:
    account = await _create(
        client,
        user,
        "/accounts",
        **{
            "name": auto_test_name(6),
            "institution": "revolut",
            "product": "Current",
            "currency": "GBP",
            "aliases": [],
            "filing_start": "2026-03-01",
            **body,
        },
    )
    return UUID(account["id"])


async def _category(client: AsyncClient, user: RegisteredUser, **body) -> UUID:
    category = await _create(
        client, user, "/categories", name=auto_test_name(6), **body
    )
    return UUID(category["id"])


async def _read(
    client: AsyncClient, user: RegisteredUser, path: str, **query
) -> Any:
    response = await client.get(path, params=query, headers=user.headers)
    assert response.status_code == 200, response.text
    return response.json()


def _lines(page: dict) -> list[tuple[dict, dict]]:
    """Every line of the page, and the row to ask for to see behind it."""
    lines = [
        ({"row": "interest"}, page["interest"]),
        ({"row": "not_filed_in"}, page["not_filed"]["money_in"]),
        ({"row": "not_filed_out"}, page["not_filed"]["money_out"]),
    ]
    for kind in ("spending", "income", "savings"):
        lines.append(({"row": "kind", "kind": kind}, page[kind]))
        for group in page[kind]["groups"]:
            row = {"row": "group", "kind": kind}
            if group["group_id"] is not None:
                row["group_id"] = group["group_id"]
            lines.append((row, group))
            lines += [
                (
                    {"row": "category", "category_id": each["category_id"]},
                    each,
                )
                for each in group["categories"]
            ]
    return lines


async def test_what_is_listed_adds_up_to_every_figure(
    client: AsyncClient, register_user, transaction_factory
):
    """Every figure of the page, the totals included, whatever is switched
    off and in either currency: what is behind it adds up to it, and there is
    nothing behind a cell without data.

    Every amount is another power of two, so a row too many or too few in any
    list shows in its sum.
    """
    # Given a group with Categories of two Kinds, one of savings outside it,
    # and money of every sort on two Accounts, interest in a vault included.
    user: RegisteredUser = await register_user()
    group = await _create(
        client, user, "/category-groups", name=auto_test_name(6)
    )
    food = await _category(client, user, group_id=group["id"])
    rent = await _category(client, user, group_id=group["id"])
    cashback = await _category(
        client, user, group_id=group["id"], kind="income"
    )
    broker = await _category(client, user, kind="savings")
    main, joint = [await _account(client, user) for _ in range(2)]
    vault = await _account(client, user, product="Savings", filing_start=None)
    trips = await _account(client, user, currency="EUR")
    march, april = datetime(2026, 3, 10, 9, 15), datetime(2026, 4, 10, 9, 15)
    for account, category, amount, day in (
        (main, food, "-1.00", march),
        (main, food, "2.00", march),
        (joint, food, "-4.00", april),
        (main, rent, "-8.00", april),
        (main, cashback, "16.00", april),
        (joint, broker, "-32.00", march),
        (main, broker, "64.00", april),
        (main, None, "-128.00", april),
        (joint, None, "256.00", april),
        (trips, food, "-16384.00", april),
        # Before the Filing Start, and still to come: behind no figure. Nor is
        # the interest of February: a vault counts from the day the others do.
        (main, food, "-512.00", datetime(2026, 2, 28, 9, 15)),
        (main, food, "-1024.00", datetime(2026, 5, 21, 9, 15)),
    ):
        await transaction_factory(
            user.user_id,
            account_id=account,
            amount=Decimal(amount),
            fee=Decimal("0.25") if category == rent else Decimal("0.00"),
            start_date=day,
            category_id=category,
        )
    for amount, day in (
        ("0.50", datetime(2026, 2, 10, 9, 15)),
        ("8192.00", april),
    ):
        await transaction_factory(
            user.user_id,
            account_id=vault,
            amount=Decimal(amount),
            start_date=day,
            transaction_type=TransactionType.INTEREST,
        )
    transfer = await transaction_factory(
        user.user_id,
        account_id=main,
        amount=Decimal("-6144.00"),
        start_date=april,
        transaction_type=TransactionType.EXTERNAL_TRANSFER,
    )
    await _create(
        client,
        user,
        "/reimbursements",
        transfer_ids=[str(transfer.id)],
        purchases=[
            {
                "date": "2026-03-12",
                "amount": "2048.00",
                "category_id": str(food),
            }
        ],
    )

    # And payments that cover several months: one made before the Filing Start,
    # two in one Category, and one that also covers days to come.
    for account, category, amount, day, first_month in (
        (main, rent, "-65536.00", datetime(2026, 2, 28, 9, 15), "2026-02-01"),
        (main, rent, "-32768.00", april, "2026-03-01"),
        (joint, broker, "131072.00", april, "2026-04-01"),
    ):
        payment = await transaction_factory(
            user.user_id,
            account_id=account,
            amount=Decimal(amount),
            start_date=day,
            category_id=category,
        )
        response = await client.patch(
            f"/transactions/{payment.id}",
            json={"spread": {"months": 3, "first_month": first_month}},
            headers=user.headers,
        )
        assert response.status_code == 200, response.text

    for narrowed in (
        # Named, as unplaced Accounts are listed by name, and theirs is random.
        {"currency": "GBP"},
        {
            "currency": "GBP",
            "hidden_category_id": [str(rent)],
            "hidden_account_id": [str(joint)],
        },
        {"currency": "EUR"},
        {"currency": "GBP", "spread": "true"},
    ):
        # When the page is read, and what is behind each of its cells.
        page = await _read(client, user, "/statistics", **narrowed)
        checked = 0
        for row, line in _lines(page):
            for span, figure in zip(
                # February has no data, March and April have, and the year.
                (*page["columns"][1:4], page["period"]),
                (*line["figures"][1:4], line["total"]),
                strict=True,
            ):
                entries = await _read(
                    client,
                    user,
                    "/statistics/entries",
                    first=span["first"],
                    last=span["last"],
                    **row,
                    **narrowed,
                )
                # Then it is what the cell says.
                if figure is None:
                    assert entries == [], (row, span)
                else:
                    listed = sum(Decimal(each["amount"]) for each in entries)
                    assert listed == Decimal(figure), (row, span)
                    checked += bool(entries)
        # And they were not all empty.
        assert checked


async def test_an_entry_says_which_it_is_the_newest_first(
    client: AsyncClient, register_user, transaction_factory
):
    """A Transaction, a Reimbursed Purchase or the rest of a split, with the
    Transaction it is in: there the page finds the Account, the Note and, for
    a split, what to open."""
    # Given a purchase, and a transfer made later that is split into one made
    # on the same day and one between the two, with 40.00 to go.
    user: RegisteredUser = await register_user()
    account = await _account(client, user)
    food = await _category(client, user)
    bought = await transaction_factory(
        user.user_id,
        account_id=account,
        amount=Decimal("-5.00"),
        start_date=datetime(2026, 3, 10, 9, 15),
        category_id=food,
    )
    transfer = await transaction_factory(
        user.user_id,
        account_id=account,
        amount=Decimal("-100.00"),
        start_date=datetime(2026, 4, 10, 9, 15),
        transaction_type=TransactionType.EXTERNAL_TRANSFER,
    )
    split = await _create(
        client,
        user,
        "/reimbursements",
        transfer_ids=[str(transfer.id)],
        purchases=[
            {"date": day, "amount": amount, "category_id": str(food)}
            for day, amount in (
                ("2026-03-10", "20.00"),
                ("2026-04-02", "40.00"),
            )
        ],
    )
    year = {"first": "2026-01-01", "last": "2026-12-31"}

    def told(entries: list[dict]) -> list[tuple]:
        return [
            (
                each["kind"],
                each["day"],
                each["amount"],
                each["transaction"]["id"],
                each["purchase"],
            )
            for each in entries
        ]

    # When what is behind the Category is read, then each says which it is.
    early, late = split["purchases"]
    entries = await _read(
        client, user, "/statistics/entries", row="kind", kind="spending", **year
    )
    assert told(entries) == [
        ("purchase", "2026-04-02", "40.00", str(transfer.id), late),
        ("purchase", "2026-03-10", "20.00", str(transfer.id), early),
        ("transaction", "2026-03-10", "5.00", str(bought.id), None),
    ]

    # And so does what the transfer has not accounted for.
    entries = await _read(
        client, user, "/statistics/entries", row="not_filed_out", **year
    )
    assert told(entries) == [
        ("remainder", "2026-04-10", "40.00", str(transfer.id), None)
    ]


async def test_nobody_elses_entries_are_listed(
    client: AsyncClient, register_user, transaction_factory
):
    """Somebody else's Category reads as one that does not exist: nothing is
    behind it."""
    # Given another User with a purchase.
    other: RegisteredUser = await register_user()
    food = await _category(client, other)
    await transaction_factory(
        other.user_id,
        account_id=await _account(client, other),
        amount=Decimal("-5.00"),
        start_date=datetime(2026, 3, 10, 9, 15),
        category_id=food,
    )
    query = {"row": "category", "first": "2026-01-01", "last": "2026-12-31"}

    async def behind(user: RegisteredUser, category: UUID) -> int:
        return len(
            await _read(
                client,
                user,
                "/statistics/entries",
                category_id=str(category),
                **query,
            )
        )

    assert await behind(other, food) == 1

    # When a User with an Account of their own asks for it.
    user: RegisteredUser = await register_user()
    await _account(client, user)
    assert await behind(user, food) == 0
    assert await behind(user, uuid4()) == 0


@pytest.mark.parametrize("row", ["category", "group", "kind"])
async def test_a_row_has_to_be_named_whole(
    client: AsyncClient, register_user, row: str
):
    """Not answered with an empty list, which would read as "nothing here"."""
    user: RegisteredUser = await register_user()
    response = await client.get(
        "/statistics/entries",
        params={"row": row, "first": "2026-03-01", "last": "2026-03-31"},
        headers=user.headers,
    )
    assert response.status_code == 422
