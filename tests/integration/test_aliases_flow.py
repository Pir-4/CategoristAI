"""Aliases through the API: names set by an edit decide what is internal.

The classification rule itself is a row case in
`tests/unit/test_revolut_parser.py`, and aliases given at creation are
covered by `test_golden_household.py`, which sends the `[accounts.*]` tables
as written. What is checked here is the other write path: aliases set by a
PATCH are stored, returned on read, and reach the parser of every later
upload - so the golden household still reads with the type counts its
`expected.toml` records.

Everything written is rolled back with the surrounding transaction.
"""

from collections import Counter, defaultdict

import pytest
from httpx import AsyncClient

from app.core import TransactionType
from tests.helpers import auto_test_name
from tests.test_data.golden import HOUSEHOLD, account_tables, load_case

pytestmark = pytest.mark.asyncio(loop_scope="session")


async def test_aliases_set_by_an_edit_make_household_transfers_internal(
    auth_client: AsyncClient,
):
    """Protects the update path of aliases, end to end: an alias the owner
    adds after creating the Account is what the next upload classifies by.
    """
    # 1. Given the household's Accounts created without aliases, and then
    # given their aliases by a PATCH.
    tables = account_tables(HOUSEHOLD)
    account_ids: dict[str, str] = {}
    for key, table in tables.items():
        fields = {k: v for k, v in table.items() if k != "aliases"}
        created = await auth_client.post(
            "/accounts", json={"name": auto_test_name(6), **fields}
        )
        assert created.status_code == 200, created.text
        account_ids[key] = created.json()["id"]
    aliased = {key: t["aliases"] for key, t in tables.items() if "aliases" in t}
    assert aliased, "the household has no aliases to set"
    for key, aliases in aliased.items():
        patched = await auth_client.patch(
            f"/accounts/{account_ids[key]}", json={"aliases": aliases}
        )
        assert patched.status_code == 200, patched.text

    # 2. When each statement is uploaded into its Account.
    files = load_case(HOUSEHOLD)
    for file in files:
        uploaded = await auth_client.post(
            f"/uploads?account_id={account_ids[file.account_key]}",
            files={"upload_file": (file.name, file.content, "text/csv")},
        )
        assert uploaded.status_code == 200, uploaded.text

    # 3. Then the accounts read back with the aliases the edit gave them.
    listed = await auth_client.get("/accounts")
    assert listed.status_code == 200, listed.text
    read = {account["id"]: account["aliases"] for account in listed.json()}
    assert {key: read[account_ids[key]] for key in aliased} == aliased

    # 4. And every file's transaction types are the ones expected.toml
    # records, Internal Transfers between the current accounts included.
    transactions = await auth_client.get("/transactions")
    assert transactions.status_code == 200, transactions.text
    types: defaultdict[str, Counter[TransactionType]] = defaultdict(Counter)
    for transaction in transactions.json():
        types[transaction["account_id"]][
            TransactionType(transaction["transaction_type"])
        ] += 1
    assert {
        file.name: dict(types[account_ids[file.account_key]]) for file in files
    } == {file.name: file.reading.types for file in files}
