"""The golden household through the real app, checked against the bank.

The unit test reads the same files through `read_statement` alone
(`tests/unit/test_golden_statements.py`). This one sends them where an owner
sends them - over HTTP, into Accounts created through the API, through the
upload and the confirmation, into Postgres and back out of the balance
endpoint - and holds the result to the same `expected.toml`. A figure that
the seam gets right and the app gets wrong can only be caught here.

Everything written is rolled back with the surrounding transaction.
"""

from collections import Counter
from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import TransactionType
from app.models import User
from app.services.balance_service import confirmed_transactions
from app.services.statement_reader import read_statement
from tests.helpers import RegisteredUser, auto_test_name
from tests.test_data.golden import (
    HOUSEHOLD,
    Divergence,
    Reading,
    account_tables,
    load_case,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

FILES = load_case(HOUSEHOLD)


def _money(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)


async def _upload_and_confirm(
    client: AsyncClient, account_id: str, name: str, content: bytes
) -> Reading:
    """One statement in, confirmed, and read back as the owner sees it."""
    uploaded = await client.post(
        f"/uploads?account_id={account_id}",
        files={"upload_file": (name, content, "text/csv")},
    )
    assert uploaded.status_code == 200, uploaded.text
    draft = uploaded.json()

    confirmed = await client.post(
        f"/uploads/{draft['batch_id']}/confirm",
        json={"available_balance": draft["balance"]["available"]},
    )
    assert confirmed.status_code == 200, confirmed.text

    balance = await client.get(f"/accounts/{account_id}/balance")
    assert balance.status_code == 200, balance.text
    figures = balance.json()

    counters = draft["counters"]
    divergence = draft["balance"]["divergence"]
    reconciled = figures["reconciled_through"]
    return Reading(
        total=counters["total_rows"],
        parsed=counters["saved"],
        foreign_product=counters["foreign_product"],
        skipped=counters["skipped"],
        failed=counters["failed"],
        booked=Decimal(figures["booked"]),
        available=Decimal(figures["available"]),
        reported_booked=_money(draft["balance"]["reported_booked"]),
        booked_through=(
            None if reconciled is None else date.fromisoformat(reconciled)
        ),
        divergence=(
            None
            if divergence is None
            else Divergence(
                row=divergence["row_number"],
                difference=Decimal(divergence["difference"]),
            )
        ),
        types=dict(
            Counter(
                TransactionType(t["transaction_type"])
                for t in draft["transactions"]
            )
        ),
    )


async def test_the_golden_household_reads_through_the_app_as_the_bank_wrote_it(
    client: AsyncClient, register_user, session: AsyncSession
):
    """Protects two things the unit layer cannot see.

    The figures and counters the API reports - after a real upload and a real
    confirmation - are the ones the bank's own statement implies. And the
    chain the database hands back, ordered by the SQL `CHAIN_ORDER`, is the
    chain `read_statement` builds in Python with `chain_key`: two copies of
    one order, and the balance is only right while they agree.
    """
    # 1. Given an owner with every Account of the household, created through
    # the API from the [accounts.*] tables as written - all of them before
    # any upload, because a pocket transfer is internal only when the
    # pocket is one of the owner's Accounts.
    owner: RegisteredUser = await register_user()
    client.headers.update(owner.headers)
    account_ids: dict[str, str] = {}
    for key, table in account_tables(HOUSEHOLD).items():
        created = await client.post(
            "/accounts", json={"name": auto_test_name(6), **table}
        )
        assert created.status_code == 200, created.text
        account_ids[key] = created.json()["id"]

    # 2. When each statement is uploaded into its Account and confirmed.
    readings = {
        file.name: await _upload_and_confirm(
            client, account_ids[file.account_key], file.name, file.content
        )
        for file in FILES
    }

    # 3. Then the database's chain order is read_statement's, row for row.
    # Checked first: a chain in the wrong order also moves the figures, and
    # this names the cause rather than the symptom.
    user = await session.get(User, owner.user_id)
    assert user is not None
    for file in FILES:
        stored = await confirmed_transactions(
            session, user, UUID(account_ids[file.account_key])
        )
        statement = read_statement(file.content, file.account, file.accounts)
        assert [t.statement_position for t in stored] == [
            t.statement_position for t in statement.transactions
        ], f"{file.id}: database chain order differs from read_statement"

    # 4. And the app reads every file as expected.toml says the bank wrote
    # it. Compared whole, so a failure shows every file and field that moved.
    assert readings == {file.name: file.reading for file in FILES}
