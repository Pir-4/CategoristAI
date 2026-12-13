import time
from datetime import datetime
from datetime import time as time_of_day
from decimal import Decimal
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import BankState, TransactionType, elapsed_ms
from app.core.exceptions import (
    AccountNameAlreadyTakenError,
    AccountNotFoundError,
    IncompleteOpeningBalanceError,
    UnknownAccountProductError,
)
from app.models import Account, Transaction, User
from app.schemas import AccountCreate, AccountUpdate
from app.services.institution_parser import products_for

logger = structlog.get_logger(__name__)

OPENING_BALANCE_MERCHANT = "Opening balance"


def build_opening_transaction(
    account_id: UUID, amount: Decimal, applies_from: datetime
) -> Transaction:
    """The money an account already held when it was adopted.

    A Transaction of its own type rather than a column on the account: it is
    dated, it shows up in the history where the owner can see where the count
    started, and it is excluded from spending statistics by type the same way
    an Internal Transfer is - without any statistic having to inspect
    merchants or amounts. It belongs to no upload batch, so it is history
    from the moment it exists.
    """
    return Transaction(
        account_id=account_id,
        start_date=applies_from,
        completed_date=applies_from,
        amount=amount,
        fee=Decimal("0.00"),
        merchant=OPENING_BALANCE_MERCHANT,
        transaction_type=TransactionType.OPENING_BALANCE,
        bank_state=BankState.SETTLED,
        # The bank printed no figure beside this: the owner stated it.
        reported_balance=None,
        raw_data={},
    )


async def create_account(
    session: AsyncSession,
    data: AccountCreate,
    user: User,
) -> Account:
    """Create an account. Name uniqueness is decided by the database.

    A pre-check would not hold - two concurrent requests both pass it - so the
    unique constraint on (user_id, name) is what actually decides, and the
    IntegrityError is translated here instead of reaching the client as a 500
    with a stacktrace.
    """
    started = time.perf_counter()
    # user_id comes from contextvars (bound by get_current_user).
    logger.info(
        "account.create.started",
        name=data.name,
        institution=str(data.institution),
        institution_acc_name=data.institution_acc_name,
        # A count, not the names: an alias is often a person's name.
        alias_count=len(data.aliases),
        currency=str(data.currency),
        product=str(data.product),
        has_opening_balance=data.opening_balance is not None,
    )

    # Checked against the institution's own vocabulary rather than a global
    # enum: a product is the bank's word, so what is valid here depends on
    # which bank this is. The parser owns that list.
    known_products = products_for(data.institution)
    if data.product not in known_products:
        error = UnknownAccountProductError(
            product=data.product,
            institution=str(data.institution),
            known_products=sorted(known_products),
        )
        logger.warning(
            "account.create.rejected",
            duration_ms=elapsed_ms(started),
            **error.log_fields(),
        )
        raise error

    # Both halves or neither: an amount with no date has nothing to anchor it
    # to, and a date with no amount anchors nothing. Checked here rather than
    # in the schema so the refusal carries its own stable code instead of the
    # generic request-validation one.
    opening_amount = data.opening_balance
    opening_date = data.opening_balance_date
    if (opening_amount is None) != (opening_date is None):
        error = IncompleteOpeningBalanceError(
            has_amount=opening_amount is not None,
            has_date=opening_date is not None,
        )
        logger.warning(
            "account.create.rejected",
            duration_ms=elapsed_ms(started),
            **error.log_fields(),
        )
        raise error

    new_account = Account(
        user_id=user.id,
        name=data.name,
        institution=data.institution,
        institution_acc_name=data.institution_acc_name,
        aliases=data.aliases,
        currency=data.currency,
        product=data.product,
    )
    session.add(new_account)

    try:
        # Flushed before the opening transaction is built: the primary key is
        # a Python-side column default, so `new_account.id` is still None
        # until the INSERT is emitted, and the transaction's FK would be too.
        await session.flush()
        if opening_amount is not None and opening_date is not None:
            session.add(
                build_opening_transaction(
                    account_id=new_account.id,
                    amount=opening_amount,
                    # Midnight: balances are answered at end-of-day
                    # granularity, so the anchor is in effect for the whole
                    # of its own day.
                    applies_from=datetime.combine(
                        opening_date, time_of_day.min
                    ),
                )
            )
        await session.commit()
    except IntegrityError as ex:
        await session.rollback()
        # The only constraint reachable here is (user_id, name): the user_id
        # FK is satisfied by the authenticated caller.
        error = AccountNameAlreadyTakenError(name=data.name)
        logger.warning(
            "account.create.rejected",
            duration_ms=elapsed_ms(started),
            **error.log_fields(),
        )
        raise error from ex

    await session.refresh(new_account)
    logger.info(
        "account.created",
        account_id=str(new_account.id),
        name=new_account.name,
        institution=str(new_account.institution),
        currency=str(new_account.currency),
        product=str(new_account.product),
        opening_balance=(
            str(opening_amount) if opening_amount is not None else None
        ),
        duration_ms=elapsed_ms(started),
    )
    return new_account


async def get_accounts(
    session: AsyncSession,
    user: User,
) -> list[Account]:
    result = await session.execute(
        select(Account).where(Account.user_id == user.id)
    )
    accounts = list(result.scalars().all())
    logger.debug("accounts.listed", count=len(accounts))
    return accounts


async def get_account_by_id(
    session: AsyncSession,
    user: User,
    account_id: UUID,
) -> Account | None:
    """Look up one of this user's accounts. None means "not theirs, or gone".

    Returning None rather than raising keeps the verdict with the caller: the
    upload flow and the accounts endpoints both want a 404, but they word the
    surrounding log line differently.
    """
    result = await session.execute(
        select(Account).where(
            Account.user_id == user.id, Account.id == account_id
        )
    )
    account = result.scalar_one_or_none()
    logger.debug(
        "account.get", account_id=str(account_id), found=account is not None
    )
    return account


async def update_account(
    account_id: UUID,
    data: AccountUpdate,
    session: AsyncSession,
    user: User,
) -> Account:
    """Apply a partial update. Raises AccountNotFoundError if there is none.

    The not-found branch raises instead of returning None so that the outcome
    is logged where the fields are - the endpoint would only see an absence.
    """
    started = time.perf_counter()
    payload = data.model_dump(exclude_none=True)
    changed_fields = sorted(payload)
    logger.info("account.update.started", fields=changed_fields)

    account = await get_account_by_id(session, user, account_id)
    if not account:
        error = AccountNotFoundError(account_id=str(account_id))
        logger.warning(
            "account.update.rejected",
            duration_ms=elapsed_ms(started),
            **error.log_fields(),
        )
        raise error

    if not payload:
        # Nothing to apply - skip the commit and the refresh, and do not log
        # this as an update that happened. The fetch above still ran: an
        # unknown id is a 404 however empty the body is.
        logger.info(
            "account.update.skipped",
            reason="empty_payload",
            duration_ms=elapsed_ms(started),
        )
        return account

    for key, value in payload.items():
        setattr(account, key, value)

    try:
        await session.commit()
    except IntegrityError as ex:
        await session.rollback()
        error = AccountNameAlreadyTakenError(name=payload.get("name"))
        logger.warning(
            "account.update.rejected",
            duration_ms=elapsed_ms(started),
            **error.log_fields(),
        )
        raise error from ex

    await session.refresh(account)
    logger.info(
        "account.updated",
        fields=changed_fields,
        duration_ms=elapsed_ms(started),
    )
    return account
