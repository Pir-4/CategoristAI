"""Fixtures and pytest hooks. Nothing here is meant to be imported.

Constants, helper functions and test data live in `tests/helpers.py` and
`tests/test_data/` - see the module docstring of `tests/helpers.py` for why.

Isolation strategy: every test runs inside a database transaction that is
rolled back when the test ends. Nothing is ever committed, so the suite writes
no permanent rows and needs no cleanup — there is not a single DELETE in it.

The application under test shares the test's session through FastAPI's
`dependency_overrides`, which is what lets its own `commit()` calls land on a
SAVEPOINT instead of the real transaction.
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.api.dependencies import get_today
from app.core import (
    BatchStatus,
    Currency,
    TransactionType,
    UserRole,
    settings,
)
from app.core.database import get_session
from app.main import app
from app.models import Account, Category, Transaction, UploadBatch
from app.services.user_service import get_user_by_login
from tests.helpers import (
    TEST_ORIGIN,
    RegisteredUser,
    auto_test_login,
    auto_test_name,
    refresh_cookie,
)
from tests.test_data.ledger import (
    SEED_AMOUNT,
    SEED_BANK_STATE,
    SEED_CURRENCY,
    SEED_FEE,
    SEED_INSTITUTION,
    SEED_PRODUCT,
    SEED_START_DATE,
    SEED_TRANSACTION_TYPE,
)
from tests.test_data.statistics_cases import TODAY
from tests.test_data.users import DEFAULT_PASSWORD

engine = create_async_engine(str(settings.data_base.sql_url))


@pytest.fixture
async def session():
    async with engine.connect() as connection:
        transaction = await connection.begin()
        # create_savepoint: the app calls commit() itself; without this it
        # would commit our outer transaction for real.
        db_session = AsyncSession(
            bind=connection,
            join_transaction_mode="create_savepoint",
            expire_on_commit=False,
        )
        try:
            yield db_session
        finally:
            await db_session.close()
            await transaction.rollback()


@pytest.fixture
async def client(session: AsyncSession):
    app.dependency_overrides[get_session] = lambda: session
    # The prefix is written out here, not imported from the app: it is the
    # contract the frontend calls, so changing it in the app must break the
    # suite. A relative path like "/auth/login" is sent to /api/v1/auth/login.
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url=f"{TEST_ORIGIN}/api/v1"
    ) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def today(client: AsyncClient) -> date:
    """The day the Statistics are read on, for a file that asks for it with
    `usefixtures`. `client` clears the overrides when the test ends."""
    app.dependency_overrides[get_today] = lambda: TODAY
    return TODAY


@pytest.fixture
async def auth_client(client: AsyncClient):
    """A client already registered and authenticated as a throwaway user."""
    login = auto_test_login()
    response = await client.post(
        "/auth/register", json={"login": login, "password": DEFAULT_PASSWORD}
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return client


@pytest.fixture
def account_factory(auth_client: AsyncClient):
    async def create(
        name: str | None = None,
        aliases: list[str] | None = None,
        currency: str = str(SEED_CURRENCY),
        product: str = SEED_PRODUCT,
        institution: str = str(SEED_INSTITUTION),
        opening_balance: str | None = None,
        opening_balance_date: str | None = None,
        filing_start: str | None = None,
        expect_status: int = 200,
    ) -> dict:
        payload = {
            "name": name or auto_test_name(6),
            "institution": institution,
            "aliases": aliases or [],
            "currency": currency,
            "product": product,
        }
        if opening_balance is not None:
            payload["opening_balance"] = opening_balance
        if opening_balance_date is not None:
            payload["opening_balance_date"] = opening_balance_date
        if filing_start is not None:
            payload["filing_start"] = filing_start

        response = await auth_client.post("/accounts", json=payload)
        assert response.status_code == expect_status, response.text
        return response.json()

    return create


@pytest.fixture
def category_factory(session: AsyncSession):
    """A category for any user, written straight through the model.

    No endpoint creates categories, so the model is the only way in - and the
    ownership tests need a category belonging to somebody who is not the
    caller, which no endpoint would ever grant. Flushed, never committed, so
    it dies with the test transaction like everything else.
    """

    async def create(user_id: UUID, name: str | None = None) -> Category:
        category = Category(user_id=user_id, name=name or auto_test_name(6))
        session.add(category)
        await session.flush()
        return category

    return create


@pytest.fixture
def transaction_factory(session: AsyncSession):
    """A transaction - and, unless one is given, the account under it.

    Same reasoning as `category_factory`: the only API path to a transaction
    is a CSV upload, and there is none at all to another user's data. The
    defaults come from `tests/test_data/ledger.py`, so every seeded row has
    the shape a real Revolut import produces.
    """

    async def create(
        user_id: UUID,
        *,
        account_id: UUID | None = None,
        merchant: str | None = None,
        amount: Decimal = SEED_AMOUNT,
        start_date: datetime = SEED_START_DATE,
        completed_date: datetime | None = None,
        occurrence: int = 0,
        bank_state=SEED_BANK_STATE,
        reported_balance: Decimal | None = None,
        transaction_type: TransactionType = SEED_TRANSACTION_TYPE,
        currency: Currency = SEED_CURRENCY,
        batch_status: BatchStatus | None = None,
        fee: Decimal = SEED_FEE,
        category_id: UUID | None = None,
    ) -> Transaction:
        """`currency` applies only to the account created here.
        `completed_date` left out is the moment of `start_date`.
        `batch_status` puts the row in an Upload Batch of that status; left
        out, the row belongs to no batch, which counts as confirmed (the
        Opening Balance is entered that way)."""
        if account_id is None:
            account = Account(
                user_id=user_id,
                name=auto_test_name(6),
                institution=SEED_INSTITUTION,
                currency=currency,
                product=SEED_PRODUCT,
            )
            session.add(account)
            await session.flush()
            account_id = account.id

        batch_id = None
        if batch_status is not None:
            batch = UploadBatch(account_id=account_id, status=batch_status)
            session.add(batch)
            await session.flush()
            batch_id = batch.id

        transaction = Transaction(
            account_id=account_id,
            batch_id=batch_id,
            start_date=start_date,
            completed_date=completed_date or start_date,
            amount=amount,
            fee=fee,
            merchant=merchant or auto_test_name(6),
            transaction_type=transaction_type,
            bank_state=bank_state,
            reported_balance=reported_balance,
            occurrence=occurrence,
            category_id=category_id,
            raw_data={},
        )
        session.add(transaction)
        await session.flush()
        return transaction

    return create


@pytest.fixture
def register_user(client: AsyncClient, session: AsyncSession):
    """Create a user through the real /auth/register endpoint.

    `role` is applied directly in the database because nothing in the API
    grants admin - it is a deliberate out-of-band operation. The change is
    flushed, not committed, so it dies with the test transaction, and the
    already-issued access token stays valid: the role is read from the
    database on every request.

    Like a browser, the client keeps the refresh cookie the registration set:
    a bare `client.post("/auth/refresh")` presents the latest user's token.
    """

    async def create(
        login: str | None = None,
        password: str = DEFAULT_PASSWORD,
        role: UserRole | None = None,
    ) -> RegisteredUser:
        login = login or auto_test_login()
        response = await client.post(
            "/auth/register", json={"login": login, "password": password}
        )
        assert response.status_code == 200, response.text
        body = response.json()
        cookie = refresh_cookie(response)
        assert cookie is not None, response.headers

        db_user = await get_user_by_login(session, login)
        assert db_user is not None
        if role is not None:
            db_user.role = role
            await session.flush()

        return RegisteredUser(
            login=login,
            password=password,
            user_id=db_user.id,
            access_token=body["access_token"],
            refresh_token=cookie.value,
        )

    return create


@pytest.fixture
async def admin(register_user) -> RegisteredUser:
    return await register_user(role=UserRole.ADMIN)
