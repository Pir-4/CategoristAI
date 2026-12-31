"""Income through the API: what the bank called a row does not decide it, and
interest is income without being filed.

What the figures then add up to is the calculator's
(`tests/unit/test_statistics_income.py`).
"""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

import pytest
from httpx import AsyncClient

from app.core import BankState, TransactionType
from tests.helpers import (
    RegisteredUser,
    auto_test_name,
    create_account,
    create_category,
)

pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.usefixtures("today"),
]

DAY = datetime(2026, 3, 10, 9, 15)


async def _statistics(client: AsyncClient, user: RegisteredUser) -> dict:
    response = await client.get("/statistics", headers=user.headers)
    assert response.status_code == 200, response.text
    return response.json()


async def test_the_category_and_not_the_bank_says_what_income_is(
    client: AsyncClient, register_user, transaction_factory
):
    """ADR-0008: a salary arrived as an external transfer, and money taken
    back from a broker as income. Each counts by the Kind of its Category."""
    # Given a salary and a withdrawal, both typed the wrong way round.
    user: RegisteredUser = await register_user()
    account = await create_account(client, user)

    async def file(kind, amount, bank_type) -> str:
        name = auto_test_name(6)
        category = await create_category(client, user, name=name, kind=kind)
        await transaction_factory(
            user.user_id,
            account_id=account,
            amount=Decimal(amount),
            start_date=DAY,
            category_id=category,
            transaction_type=bank_type,
        )
        return name

    transfer = TransactionType.EXTERNAL_TRANSFER
    salary = await file("income", "1000.00", transfer)
    await file("savings", "300.00", TransactionType.INCOME)
    await file("spending", "-400.00", transfer)

    # When the page is read, then the salary alone is income, under its name.
    page = await _statistics(client, user)
    assert page["income"]["total"] == "1000.00"
    [group] = page["income"]["groups"]
    assert [row["name"] for row in group["categories"]] == [salary]
    # And what came back lowers what was put aside.
    assert page["savings"]["total"] == "-300.00"
    assert page["what_is_left"] == {
        "net_income": "600.00",
        "savings_rate": "0.600",
        "from_earlier_money": None,
        "provisional": False,
    }


async def test_interest_is_income_and_is_never_asked_about(
    client: AsyncClient, register_user, transaction_factory
):
    """By the same rule of what counts as anything filed. A vault has no
    Filing Start of its own: it counts from the earliest one there is."""
    # Given an Account filed from 5 March with a payment, and a vault.
    user: RegisteredUser = await register_user()
    main = await create_account(client, user, filing_start="2026-03-05")
    vault = await create_account(client, user, product="Savings")
    await transaction_factory(
        user.user_id, account_id=main, amount=Decimal("-9.00"), start_date=DAY
    )

    async def interest(account: UUID, amount: str, **shape):
        await transaction_factory(
            user.user_id,
            account_id=account,
            amount=Decimal(amount),
            transaction_type=TransactionType.INTEREST,
            **{"start_date": DAY, **shape},
        )

    # These count: 1 + 2 + 4 - 0.50 = 6.50.
    await interest(main, "1.00")
    await interest(vault, "2.00", start_date=datetime(2026, 3, 5))
    await interest(vault, "4.00", fee=Decimal("0.50"))
    # These do not.
    await interest(main, "8.00", start_date=datetime(2026, 3, 4))
    await interest(vault, "16.00", start_date=datetime(2026, 3, 4))
    await interest(vault, "32.00", bank_state=BankState.REVERTED)

    # When the page is read.
    page = await _statistics(client, user)

    # Then it is income, in a row of its own and in no Category.
    march = [None, None, "6.50", "0.00", "0.00"] + [None] * 7
    assert page["interest"] == {"figures": march, "total": "6.50"}
    assert page["income"] == {**page["interest"], "groups": []}
    # And it is not left to file, as the payment is.
    assert page["not_filed"]["money_in"]["total"] == "0.00"
    assert page["what_is_left"]["provisional"] is True

    # Nor is it anything the User has filed.
    assert page["anything_filed"] is False


async def test_without_a_filing_start_a_vault_counts_from_the_first_payment(
    client: AsyncClient, register_user, transaction_factory
):
    """Its own interest, however old, does not open the page."""
    # Given no Filing Start anywhere, and interest older than the payment.
    user: RegisteredUser = await register_user()
    main = await create_account(client, user)
    vault = await create_account(client, user, product="Savings")
    await transaction_factory(
        user.user_id, account_id=main, amount=Decimal("-9.00"), start_date=DAY
    )
    for day in (datetime(2026, 1, 10), datetime(2026, 4, 10)):
        await transaction_factory(
            user.user_id,
            account_id=vault,
            amount=Decimal("2.00"),
            start_date=day,
            transaction_type=TransactionType.INTEREST,
        )

    # When the page is read, then the months begin with the payment's.
    page = await _statistics(client, user)
    assert page["interest"]["figures"][:4] == [None, None, "0.00", "2.00"]
