"""Aliases end to end: names set through the API decide what is internal.

The classification rule itself is a row case in
`tests/unit/test_revolut_parser.py`. What is checked here is the wiring: an
alias given at create or at update is stored, returned on read, and reaches
the parser of every later upload - so the golden household, uploaded through
the real app, reads with the type counts its `expected.toml` records.

Everything written is rolled back with the surrounding transaction.
"""

from collections import Counter, defaultdict

import pytest
from httpx import AsyncClient

from app.core import TransactionType
from tests.helpers import auto_test_name
from tests.test_data.golden import HOUSEHOLD, GoldenFile, load_case

pytestmark = pytest.mark.asyncio(loop_scope="session")

# The account whose aliases arrive by PATCH rather than at creation, so the
# update path is proven by what the upload makes of it.
ALIASED_LATER = "joint.csv"


def _payload(file: GoldenFile, *, with_aliases: bool) -> dict:
    account = file.account
    payload = {
        "name": auto_test_name(6),
        "institution": str(account.institution),
        "institution_acc_name": account.institution_acc_name,
        "currency": str(account.currency),
        "product": account.product,
    }
    if with_aliases:
        payload["aliases"] = account.aliases
    return payload


async def test_household_uploaded_into_aliased_accounts_reads_its_types(
    auth_client: AsyncClient,
):
    """Given the household's Accounts created through the API with their
    aliases - one of them given its aliases by a later PATCH -
    When each statement is uploaded into its Account,
    Then the read accounts carry the aliases, and every file's transaction
    types are the ones `expected.toml` records, Internal Transfers included.
    """
    files = load_case(HOUSEHOLD)
    account_ids: dict[str, str] = {}
    for file in files:
        created = await auth_client.post(
            "/accounts",
            json=_payload(file, with_aliases=file.name != ALIASED_LATER),
        )
        assert created.status_code == 200, created.text
        account_ids[file.name] = created.json()["id"]
    later = next(file for file in files if file.name == ALIASED_LATER)
    patched = await auth_client.patch(
        f"/accounts/{account_ids[ALIASED_LATER]}",
        json={"aliases": later.account.aliases},
    )
    assert patched.status_code == 200, patched.text

    for file in files:
        uploaded = await auth_client.post(
            f"/uploads?account_id={account_ids[file.name]}",
            files={"upload_file": (file.name, file.content, "text/csv")},
        )
        assert uploaded.status_code == 200, uploaded.text

    listed = await auth_client.get("/accounts")
    assert listed.status_code == 200, listed.text
    aliases = {account["id"]: account["aliases"] for account in listed.json()}
    assert {file.name: aliases[account_ids[file.name]] for file in files} == {
        file.name: file.account.aliases for file in files
    }

    transactions = await auth_client.get("/transactions")
    assert transactions.status_code == 200, transactions.text
    types: defaultdict[str, Counter[TransactionType]] = defaultdict(Counter)
    for transaction in transactions.json():
        types[transaction["account_id"]][
            TransactionType(transaction["transaction_type"])
        ] += 1
    assert {
        file.name: dict(types[account_ids[file.name]]) for file in files
    } == {file.name: file.reading.types for file in files}
