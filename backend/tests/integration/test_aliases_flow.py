"""Aliases through the API: whenever one is added or removed, it decides
which transfers are internal, those already saved included.

The rule itself is a row case in `tests/unit/test_revolut_parser.py`, and
aliases given at creation, before any upload, are covered by
`test_golden_household.py`. Checked here is that the order does not matter:
the golden household ends with the type counts its `expected.toml` records
whether its aliases come before the statements or after them.

Everything written is rolled back with the surrounding transaction.
"""

from collections import Counter
from uuid import UUID

import pytest
from httpx import AsyncClient, Response

from app.core import ErrorCode, TransactionStatus, TransactionType
from tests.helpers import RegisteredUser, auto_test_name
from tests.test_data.golden import (
    HOUSEHOLD,
    GoldenFile,
    account_tables,
    golden_file,
    load_case,
)

pytestmark = pytest.mark.asyncio(loop_scope="session")

FILES = load_case(HOUSEHOLD)
ALIASES: dict[str, list[str]] = {
    key: table["aliases"]
    for key, table in account_tables(HOUSEHOLD).items()
    if "aliases" in table
}


async def _create_household(client: AsyncClient) -> dict[str, str]:
    """The household's Accounts, created without aliases: their ids by key."""
    account_ids: dict[str, str] = {}
    for key, table in account_tables(HOUSEHOLD).items():
        fields = {k: v for k, v in table.items() if k != "aliases"}
        created = await client.post(
            "/accounts", json={"name": auto_test_name(6), **fields}
        )
        assert created.status_code == 200, created.text
        account_ids[key] = created.json()["id"]
    return account_ids


async def _set_aliases(
    client: AsyncClient, account_id: str, aliases: list[str]
) -> None:
    patched = await client.patch(
        f"/accounts/{account_id}", json={"aliases": aliases}
    )
    assert patched.status_code == 200, patched.text


async def _upload(
    client: AsyncClient,
    account_id: str,
    file: GoldenFile,
    *,
    confirm: bool = False,
) -> None:
    uploaded = await client.post(
        f"/uploads?account_id={account_id}",
        files={"upload_file": (file.name, file.content, "text/csv")},
    )
    assert uploaded.status_code == 200, uploaded.text
    if confirm:
        draft = uploaded.json()
        confirmed = await client.post(
            f"/uploads/{draft['batch_id']}/confirm",
            json={"available_balance": draft["balance"]["available"]},
        )
        assert confirmed.status_code == 200, confirmed.text


async def _transactions(client: AsyncClient) -> list[dict]:
    response = await client.get("/transactions")
    assert response.status_code == 200, response.text
    return response.json()


def _types(
    transactions: list[dict], account_id: str
) -> dict[TransactionType, int]:
    return dict(
        Counter(
            TransactionType(t["transaction_type"])
            for t in transactions
            if t["account_id"] == account_id
        )
    )


async def test_aliases_set_by_an_edit_make_household_transfers_internal(
    auth_client: AsyncClient,
):
    """Protects the update path of aliases, end to end: an alias the owner
    adds after creating the Account is what an upload classifies by.
    """
    # 1. Given the household's Accounts created without aliases, and then
    # given their aliases by a PATCH.
    account_ids = await _create_household(auth_client)
    for key, aliases in ALIASES.items():
        await _set_aliases(auth_client, account_ids[key], aliases)

    # 2. When each statement is uploaded into its Account.
    for file in FILES:
        await _upload(auth_client, account_ids[file.account_key], file)

    # 3. Then the accounts read back with the aliases the edit gave them.
    listed = await auth_client.get("/accounts")
    assert listed.status_code == 200, listed.text
    read = {account["id"]: account["aliases"] for account in listed.json()}
    assert {key: read[account_ids[key]] for key in ALIASES} == ALIASES

    # 4. And every file's transaction types are the ones expected.toml
    # records, Internal Transfers between the current accounts included.
    transactions = await _transactions(auth_client)
    assert {
        file.name: _types(transactions, account_ids[file.account_key])
        for file in FILES
    } == {file.name: file.reading.types for file in FILES}


async def test_aliases_added_after_the_statements_end_at_the_same_types(
    auth_client: AsyncClient,
):
    """Protects the reason aliases are re-applied: a User learns how a bank
    spells an Account from a statement already uploaded and confirmed, so
    the order of the two must not matter (ADR-0004, amendment). Only the type
    moves: a Balance never reads it.
    """
    # 1. Given the household's statements confirmed before any alias exists.
    account_ids = await _create_household(auth_client)
    for file in FILES:
        await _upload(
            auth_client, account_ids[file.account_key], file, confirm=True
        )
    before = await auth_client.get("/accounts/balances")
    assert before.status_code == 200, before.text

    # 2. When the Accounts are given their aliases.
    for key, aliases in ALIASES.items():
        await _set_aliases(auth_client, account_ids[key], aliases)

    # 3. Then every file's types are the ones expected.toml records.
    transactions = await _transactions(auth_client)
    assert {
        file.name: _types(transactions, account_ids[file.account_key])
        for file in FILES
    } == {file.name: file.reading.types for file in FILES}

    # 4. And no Balance has moved.
    after = await auth_client.get("/accounts/balances")
    assert after.json() == before.json()


INTERNAL = TransactionType.INTERNAL_TRANSFER
EXTERNAL = TransactionType.EXTERNAL_TRANSFER

SAVINGS_NAMES = {
    # How personal.csv spells the savings vault, and how often.
    "GBP Savings": 4,
    "pocket GBP Savings from GBP": 1,
}


async def _create(client: AsyncClient, product: str, aliases: list[str]) -> str:
    created = await client.post(
        "/accounts",
        json={
            "name": auto_test_name(6),
            "institution": "revolut",
            "currency": "GBP",
            "product": product,
            "aliases": aliases,
        },
    )
    assert created.status_code == 200, created.text
    return created.json()["id"]


def _named(transactions: list[dict], alias: str) -> list[dict]:
    """The transfers whose text contains `alias`."""
    return [t for t in transactions if alias in t["merchant"]]


async def test_a_name_stays_internal_while_any_account_claims_it(
    auth_client: AsyncClient,
):
    """Protects that every write moving an alias re-applies the rule, against
    all the names left: creating, editing and deleting an Account do, closing
    and reopening one do not. The statement stays a Draft throughout: its
    rows count like confirmed ones.
    """

    async def types() -> set[TransactionType]:
        named = _named(await _transactions(auth_client), "GBP Savings")
        assert len(named) == sum(SAVINGS_NAMES.values())
        return {TransactionType(t["transaction_type"]) for t in named}

    # 1. Given a statement whose transfers name a pocket nobody tracks.
    personal = await _create(auth_client, "Current", [])
    await _upload(auth_client, personal, golden_file(HOUSEHOLD, "personal.csv"))
    assert await types() == {EXTERNAL}

    # 2. When an Account is created with that name, they become internal, and
    #    stay so when it is closed and reopened.
    pocket = await _create(auth_client, "Savings", ["GBP Savings"])
    assert await types() == {INTERNAL}
    for is_active in (False, True):
        switched = await auth_client.patch(
            f"/accounts/{pocket}", json={"is_active": is_active}
        )
        assert switched.status_code == 200, switched.text
        assert await types() == {INTERNAL}

    # 3. When the pocket gives the name up while another Account claims it,
    #    nothing moves. An alias of the Account the rows are in claims nothing.
    twin = await _create(auth_client, "Savings", ["GBP Savings"])
    await _set_aliases(auth_client, personal, ["GBP Savings"])
    await _set_aliases(auth_client, pocket, [])
    assert await types() == {INTERNAL}

    # 4. When the last Account claiming it is deleted, they are external again.
    deleted = await auth_client.delete(f"/accounts/{twin}")
    assert deleted.status_code == 204, deleted.text
    assert await types() == {EXTERNAL}


async def test_an_alias_never_moves_the_rows_of_a_vaults_own_export(
    auth_client: AsyncClient,
):
    """Protects the rows that are internal by construction. A vault can hold
    them beside rows of an account export, which the aliases do decide, so
    neither its Product nor a merchant the owner may edit tells them apart.
    """
    # 1. Given a vault holding both kinds of export, one row of its own
    #    renamed by hand, and another vault the account export names.
    vault = await _create(auth_client, "Savings", [])
    other = await _create(auth_client, "Savings", ["GBP Savings"])
    own_export = golden_file(HOUSEHOLD, "general_vault.csv")
    await _upload(auth_client, vault, own_export, confirm=True)
    own_rows = await _transactions(auth_client)
    renamed = _named(own_rows, "Withdrawal")[0]
    edited = await auth_client.patch(
        f"/transactions/{renamed['id']}", json={"merchant": "To the car"}
    )
    assert edited.status_code == 200, edited.text
    await _upload(auth_client, vault, golden_file(HOUSEHOLD, "personal.csv"))

    async def split() -> tuple[dict[TransactionType, int], set[str]]:
        """The types of the vault's own rows, and those of the account
        export's row naming the other vault."""
        own_ids = {t["id"] for t in own_rows}
        now = await _transactions(auth_client)
        return (
            _types([t for t in now if t["id"] in own_ids], vault),
            {t["transaction_type"] for t in _named(now, "GBP Savings")},
        )

    assert await split() == (own_export.reading.types, {INTERNAL})

    # 2. When the other vault's alias is removed.
    await _set_aliases(auth_client, other, [])

    # 3. Then only the row it was read by moves.
    assert await split() == (own_export.reading.types, {EXTERNAL})


async def _save_aliases(
    client: AsyncClient, write: str, account_id: str, aliases: list[str], **more
) -> Response:
    """The Aliases, given to an existing Account or to one being created."""
    body = {"name": auto_test_name(6), "aliases": aliases, **more}
    if write == "edit":
        return await client.patch(f"/accounts/{account_id}", json=body)
    return await client.post(
        "/accounts",
        json={
            "institution": "revolut",
            "currency": "GBP",
            "product": "Savings",
            **body,
        },
    )


async def _file_under(
    client: AsyncClient, transfer: dict, category_id: UUID | None
) -> None:
    response = await client.patch(
        f"/transactions/{transfer['id']}",
        json={"category_id": category_id and str(category_id)},
    )
    assert response.status_code == 200, response.text


@pytest.mark.parametrize("write", ["edit", "create"])
@pytest.mark.parametrize(
    ("filed", "expected"),
    [
        (["category"], ErrorCode.ALIAS_TRANSFER_CATEGORISED),
        (["reimbursement"], ErrorCode.ALIAS_TRANSFER_IN_REIMBURSEMENT),
        # The one that agreeing to clear Categories does not get past.
        (
            ["category", "reimbursement"],
            ErrorCode.ALIAS_TRANSFER_IN_REIMBURSEMENT,
        ),
    ],
    ids=["category", "reimbursement", "both"],
)
async def test_an_alias_naming_a_filed_transfer_is_refused_whole(
    client: AsyncClient,
    register_user,
    category_factory,
    filed: list[str],
    expected: ErrorCode,
    write: str,
):
    """Protects the owner's filing: an Internal Transfer has no Category and
    joins no Reimbursement, so an alias that would make one of a filed
    transfer changes nothing at all, and names what is in the way. The
    preview says the same beforehand.
    """
    # 1. Given a confirmed statement with transfers to a pocket, some filed.
    user: RegisteredUser = await register_user()
    client.headers.update(user.headers)
    category = await category_factory(user.user_id)
    personal = await _create(client, "Current", [])
    pocket = await _create(client, "Savings", [])
    await _upload(
        client, personal, golden_file(HOUSEHOLD, "personal.csv"), confirm=True
    )
    outgoing = [
        t
        for t in _named(await _transactions(client), "GBP Savings")
        if t["amount"].startswith("-")
    ]
    in_the_way: dict[str, dict] = dict(zip(filed, outgoing, strict=False))
    if "category" in filed:
        await _file_under(client, in_the_way["category"], category.id)
    if "reimbursement" in filed:
        response = await client.post(
            "/reimbursements",
            json={"transfer_ids": [in_the_way["reimbursement"]["id"]]},
        )
        assert response.status_code == 200, response.text
    before = (
        (await client.get("/accounts")).json(),
        await _transactions(client),
    )

    # 2. When it is previewed, each kind is listed as the owner knows it.
    aliases = ["GBP Savings"]
    target = {"account_id": pocket} if write == "edit" else {}
    preview = await client.post(
        "/accounts/aliases/preview", json={**target, "aliases": aliases}
    )
    assert preview.status_code == 200, preview.text
    listed = {
        "category": preview.json()["categorised"],
        "reimbursement": preview.json()["in_reimbursement"],
    }
    for kind, conflicts in listed.items():
        expected_list = [
            (
                transfer["id"],
                transfer["amount"],
                "GBP",
                category.name if kind == "category" else None,
            )
            for transfer in [in_the_way.get(kind)]
            if transfer is not None
        ]
        assert conflicts["total"] == len(expected_list)
        assert [
            (t["id"], t["amount"], t["currency"], t["category_name"])
            for t in conflicts["transfers"]
        ] == expected_list

    # 3. When it is saved, it is refused, naming the transfer. Agreeing to
    #    clear Categories says nothing about a Reimbursement.
    agreement = {"clear_categories": "reimbursement" in filed}
    refused = await _save_aliases(client, write, pocket, aliases, **agreement)
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == expected
    kind = "reimbursement" if "reimbursement" in filed else "category"
    assert refused.json()["details"] == {
        "transaction_ids": [in_the_way[kind]["id"]],
        "total": 1,
    }

    # 4. Then nothing has changed, the new name included.
    assert before == (
        (await client.get("/accounts")).json(),
        await _transactions(client),
    )

    # 5. And a transfer that has left its Reimbursement is no longer in the way.
    if "reimbursement" in filed:
        [reimbursement] = (await client.get("/reimbursements")).json()
        await client.delete(f"/reimbursements/{reimbursement['id']}")
        saved = await _save_aliases(client, write, pocket, aliases, **agreement)
        assert saved.status_code == 200, saved.text


@pytest.mark.parametrize("write", ["edit", "create"])
async def test_agreeing_clears_the_categories_that_were_shown_and_no_others(
    client: AsyncClient, register_user, category_factory, write: str
):
    """Protects the owner's filing once they agree to lose some of it: what
    is cleared is what the preview listed. A transfer filed since then was
    never shown, so the agreement does not cover it.
    """
    # 1. Given a transfer to a pocket filed under a Category, covering
    #    several months and with a Note, and another filed one that the alias
    #    does not name.
    user: RegisteredUser = await register_user()
    client.headers.update(user.headers)
    category = await category_factory(user.user_id)
    personal = await _create(client, "Current", [])
    pocket = await _create(client, "Savings", [])
    await _upload(
        client, personal, golden_file(HOUSEHOLD, "personal.csv"), confirm=True
    )
    rows = await _transactions(client)
    shown, late, *_ = _named(rows, "GBP Savings")
    [unrelated] = _named(rows, "Drew Example")
    await _file_under(client, shown, category.id)
    await _file_under(client, unrelated, category.id)
    note = "For the holiday"
    noted = await client.patch(
        f"/transactions/{shown['id']}",
        json={"note": note, "spread": {"months": 12}},
    )
    assert noted.status_code == 200, noted.text
    assert noted.json()["spread"] is not None

    async def filed() -> set[str]:
        return {
            t["id"]
            for t in await _transactions(client)
            if t["category_id"] is not None
        }

    async def agreement() -> dict:
        target = {"account_id": pocket} if write == "edit" else {}
        preview = await client.post(
            "/accounts/aliases/preview",
            json={**target, "aliases": ["GBP Savings"]},
        )
        assert preview.status_code == 200, preview.text
        return {
            "clear_categories": True,
            "categorised_fingerprint": preview.json()[
                "categorised_fingerprint"
            ],
        }

    # 2. When a second transfer is filed after the preview, the agreement to
    #    it is refused and nothing is cleared.
    outdated = await agreement()
    await _file_under(client, late, category.id)
    refused = await _save_aliases(
        client, write, pocket, ["GBP Savings"], **outdated
    )
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == ErrorCode.ALIAS_TRANSFER_CATEGORISED
    assert await filed() == {shown["id"], late["id"], unrelated["id"]}

    # 3. When what is there now is agreed to, the alias applies, and takes
    #    the months covered with the Categories, but no Note.
    saved = await _save_aliases(
        client, write, pocket, ["GBP Savings"], **await agreement()
    )
    assert saved.status_code == 200, saved.text
    named = _named(await _transactions(client), "GBP Savings")
    assert {
        (t["transaction_type"], t["category_id"], t["status"], t["spread"])
        for t in named
    } == {(INTERNAL, None, TransactionStatus.UNCATEGORIZED, None)}
    assert await filed() == {unrelated["id"]}
    assert [t["note"] for t in named if t["note"] is not None] == [note]

    # 4. And removing it later does not bring the Categories back.
    await _set_aliases(client, saved.json()["id"], [])
    named = _named(await _transactions(client), "GBP Savings")
    assert {(t["transaction_type"], t["category_id"]) for t in named} == {
        (EXTERNAL, None)
    }


async def test_a_preview_counts_the_names_a_change_catches_and_writes_nothing(
    client: AsyncClient, register_user
):
    """Protects what the owner decides by: the names an alias catches, a
    longer one containing it included, and how many transfers each has - of
    this User only. Asking changes nothing.
    """
    # 1. Given two Users with the same statement, and a pocket of mine.
    other: RegisteredUser = await register_user()
    client.headers.update(other.headers)
    theirs = await _create(client, "Current", [])
    await _upload(client, theirs, golden_file(HOUSEHOLD, "personal.csv"))
    me: RegisteredUser = await register_user()
    client.headers.update(me.headers)
    personal = await _create(client, "Current", [])
    pocket = await _create(client, "Savings", ["GBP General"])
    await _upload(client, personal, golden_file(HOUSEHOLD, "personal.csv"))
    before = await _transactions(client)

    async def preview(aliases: list[str], account_id: str | None = None):
        response = await client.post(
            "/accounts/aliases/preview",
            json={"account_id": account_id, "aliases": aliases},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        return tuple(
            {each["name"]: each["transfers"] for each in body[key]}
            for key in ("to_internal", "to_external")
        )

    # 2. When a change is previewed, then it says what each name does.
    general = {
        "GBP General": 4,
        "pocket GBP General from GBP": 1,
    }
    assert await preview(["GBP Savings"], pocket) == (SAVINGS_NAMES, general)
    # An Account not created yet takes nothing away from the pocket.
    assert await preview(["GBP Savings"]) == (SAVINGS_NAMES, {})
    # The names it already has are no change.
    assert await preview(["GBP General"], pocket) == ({}, {})

    # 3. And another User's Account cannot be asked about.
    foreign = await client.post(
        "/accounts/aliases/preview",
        json={"account_id": theirs, "aliases": ["GBP Savings"]},
    )
    assert foreign.status_code == 404, foreign.text
    assert foreign.json()["code"] == ErrorCode.ACCOUNT_NOT_FOUND

    # 4. And asking wrote nothing; saving it moves my transfers, not theirs.
    assert await _transactions(client) == before
    await _set_aliases(client, pocket, ["GBP Savings"])
    mine = _named(await _transactions(client), "GBP Savings")
    assert {t["transaction_type"] for t in mine} == {INTERNAL}
    client.headers.update(other.headers)
    others = _named(await _transactions(client), "GBP Savings")
    assert {t["transaction_type"] for t in others} == {EXTERNAL}


async def _names(
    client: AsyncClient, batch_id: str | None = None
) -> dict[str, dict]:
    """What is told about each name, by the name."""
    response = await client.get(
        "/accounts/aliases/names",
        params={"batch_id": batch_id} if batch_id else {},
    )
    assert response.status_code == 200, response.text
    listed = response.json()
    by_name = {each["name"]: each for each in listed}
    assert len(by_name) == len(listed), "a name is listed twice"
    return by_name


async def test_the_names_of_external_transfers_are_listed_until_claimed(
    client: AsyncClient, register_user
):
    """Protects what the owner picks aliases from: the names their external
    transfers carry, a Draft's included, with how many each has and whose
    statements they are in - for all their statements, or for one. Another
    User's are never among them.
    """
    # 1. Given another User's Draft, a confirmed statement and a Draft of mine.
    other: RegisteredUser = await register_user()
    client.headers.update(other.headers)
    theirs = await _create(client, "Current", [])
    await _upload(client, theirs, golden_file(HOUSEHOLD, "personal.csv"))
    [their_batch] = {t["batch_id"] for t in await _transactions(client)}
    me: RegisteredUser = await register_user()
    client.headers.update(me.headers)
    personal = await _create(client, "Current", [])
    joint = await _create(client, "Current", [])
    await _upload(
        client, personal, golden_file(HOUSEHOLD, "personal.csv"), confirm=True
    )
    await _upload(client, joint, golden_file(HOUSEHOLD, "joint.csv"))
    [draft] = {
        t["batch_id"]
        for t in await _transactions(client)
        if t["account_id"] == joint
    }

    async def listed(batch_id: str | None = None) -> dict[str, tuple]:
        return {
            name: (each["transfers"], set(each["account_ids"]))
            for name, each in (await _names(client, batch_id)).items()
        }

    # 2. When the names are read, then each is there once, counted over both.
    everything = {
        "Alex Example": (4, {joint}),
        "Sam Example": (4, {personal, joint}),
        "Example Bistro": (3, {personal, joint}),
        "GBP General": (4, {personal}),
        "GBP Savings": (4, {personal}),
        "Joint Example": (4, {personal}),
        "Casey Example": (2, {personal}),
        "Taylor Example": (2, {personal}),
        "Pocket Withdrawal": (2, {personal}),
        "Drew Example": (1, {personal}),
        "Example Gym": (1, {personal}),
        "Example Pub": (1, {personal}),
        "Example Services Ltd": (1, {personal}),
        "pocket GBP General from GBP": (1, {personal}),
        "pocket GBP Savings from GBP": (1, {personal}),
    }
    assert await listed() == everything

    # 3. And those of one statement are counted over that statement alone.
    assert await listed(draft) == {
        "Alex Example": (4, {joint}),
        "Sam Example": (1, {joint}),
        "Example Bistro": (2, {joint}),
    }

    # 4. And another User's statement cannot be asked about.
    foreign = await client.get(
        "/accounts/aliases/names", params={"batch_id": their_batch}
    )
    assert foreign.status_code == 404, foreign.text
    assert foreign.json()["code"] == ErrorCode.BATCH_NOT_FOUND

    # 5. When an Account claims a name, every name containing it drops out.
    await _create(client, "Savings", ["GBP Savings"])
    assert await listed() == {
        name: told
        for name, told in everything.items()
        if name not in SAVINGS_NAMES
    }


async def test_each_name_says_whether_it_is_filed_a_pocket_and_usable(
    client: AsyncClient, register_user, category_factory
):
    """Protects what the page orders the names by, and what it lets the owner
    pick: a pocket is told by the bank's own spelling and a real currency,
    never by anything looser, and a name no alias can hold says so.
    """
    # 1. Given a confirmed statement, some of its names written over.
    user: RegisteredUser = await register_user()
    client.headers.update(user.headers)
    category = await category_factory(user.user_id)
    personal = await _create(client, "Current", [])
    await _upload(
        client, personal, golden_file(HOUSEHOLD, "personal.csv"), confirm=True
    )
    rows = await _transactions(client)
    hundred = "GBP " + "x" * 96
    for was, now in {
        "Example Gym": "GBP Rent (50%) [a+b]",
        "Example Pub": "ABC Savings",
        "Drew Example": hundred,
        "Casey Example": hundred + "x",
        "Pocket Withdrawal": "Al",
    }.items():
        for row in _named(rows, was):
            edited = await client.patch(
                f"/transactions/{row['id']}", json={"merchant": now}
            )
            assert edited.status_code == 200, edited.text

    # 2. And some filed: every transfer of two names, one way or the other,
    #    and one of the two that carry a third.
    await _file_under(client, _named(rows, "Example Bistro")[0], category.id)
    await _file_under(client, _named(rows, "Taylor Example")[0], category.id)
    [paid_back] = _named(rows, "Example Services Ltd")
    grouped = await client.post(
        "/reimbursements", json={"transfer_ids": [paid_back["id"]]}
    )
    assert grouped.status_code == 200, grouped.text

    # 3. When the names are read, then each says what it is.
    names = await _names(client)

    def those(fact: str) -> set[str]:
        return {name for name, each in names.items() if each[fact]}

    assert those("all_filed") == {"Example Bistro", "Example Services Ltd"}
    assert those("fits_bank_pattern") == {
        "GBP General",
        "GBP Savings",
        "GBP Rent (50%) [a+b]",
        hundred,
        hundred + "x",
    }
    assert set(names) - those("can_be_alias") == {hundred + "x", "Al"}

    # 4. And the longest one that can be an alias is accepted as one.
    await _create(client, "Savings", [hundred])
    assert hundred not in await _names(client)


async def _mark(client: AsyncClient, name: str, *, is_outside: bool) -> None:
    response = await client.put(
        "/accounts/aliases/names",
        json={"name": name, "is_outside": is_outside},
    )
    assert response.status_code == 204, response.text


async def _outside(client: AsyncClient, batch_id: str | None = None) -> set:
    names = await _names(client, batch_id)
    return {name for name, each in names.items() if each["is_outside"]}


async def test_a_name_marked_outside_stays_marked_until_taken_back(
    client: AsyncClient, register_user
):
    """Protects the owner's word that a name is not an Account of theirs: it
    holds for every statement, one uploaded later included, moves no transfer,
    and is nobody else's. The names stay listed, or it could not be taken back.
    """
    # 1. Given another User with the same names, and a statement of mine.
    other: RegisteredUser = await register_user()
    client.headers.update(other.headers)
    theirs = await _create(client, "Current", [])
    await _upload(client, theirs, golden_file(HOUSEHOLD, "personal.csv"))
    await _mark(client, "Sam Example", is_outside=True)
    me: RegisteredUser = await register_user()
    client.headers.update(me.headers)
    personal = await _create(client, "Current", [])
    joint = await _create(client, "Current", [])
    await _upload(client, personal, golden_file(HOUSEHOLD, "personal.csv"))
    before = await _transactions(client)
    offered = set(await _names(client))
    assert await _outside(client) == set()

    # 2. When I mark two, one of them twice, then they are marked, still
    #    listed, and no transfer has changed.
    for name in ("Sam Example", "GBP Savings", "GBP Savings"):
        await _mark(client, name, is_outside=True)
    assert await _outside(client) == {"Sam Example", "GBP Savings"}
    assert set(await _names(client)) == offered
    assert await _transactions(client) == before

    # 3. When a later statement carries one, it is marked there already.
    await _upload(client, joint, golden_file(HOUSEHOLD, "joint.csv"))
    [draft] = {
        t["batch_id"]
        for t in await _transactions(client)
        if t["account_id"] == joint
    }
    assert await _outside(client, draft) == {"Sam Example"}

    # 4. When I take one back, twice, only that one is offered again.
    for _ in range(2):
        await _mark(client, "Sam Example", is_outside=False)
    assert await _outside(client) == {"GBP Savings"}

    # 5. And the other User's word still stands.
    client.headers.update(other.headers)
    assert await _outside(client) == {"Sam Example"}


@pytest.mark.parametrize("write", ["edit", "create"])
async def test_giving_an_outside_name_to_an_account_forgets_the_mark(
    auth_client: AsyncClient, write: str
):
    """Protects what an Alias does to the owner's word: giving that very name
    to an Account takes it back, so removing the Alias offers the name again.
    A name the Alias merely catches keeps its mark, and so does one the
    Account had before: in its own statement it is somebody else.
    """
    # 1. Given names marked outside, one of them an Alias of the Account whose
    #    own statement carries it.
    joint = await _create(auth_client, "Current", ["Sam Example"])
    personal = await _create(auth_client, "Current", [])
    pocket = await _create(auth_client, "Savings", [])
    await _upload(auth_client, joint, golden_file(HOUSEHOLD, "joint.csv"))
    await _upload(auth_client, personal, golden_file(HOUSEHOLD, "personal.csv"))
    longer = "pocket GBP Savings from GBP"
    for name in ("Sam Example", "GBP Savings", longer):
        await _mark(auth_client, name, is_outside=True)

    # 2. When one is given to a pocket, and the joint Account gets another
    #    name beside the one it had.
    saved = await _save_aliases(auth_client, write, pocket, ["GBP Savings"])
    assert saved.status_code == 200, saved.text
    await _set_aliases(auth_client, joint, ["Sam Example", "Joint Example"])

    # 3. Then the Alias wins over both marks it catches.
    assert await _outside(auth_client) == {"Sam Example"}

    # 4. And once it is removed, only the name that was given is offered.
    await _set_aliases(auth_client, saved.json()["id"], [])
    names = await _names(auth_client)
    assert names["GBP Savings"]["is_outside"] is False
    assert await _outside(auth_client) == {"Sam Example", longer}
