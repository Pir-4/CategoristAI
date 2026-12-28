import time
from datetime import datetime
from datetime import time as time_of_day
from decimal import Decimal
from uuid import UUID

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import BankState, TransactionType, elapsed_ms
from app.core.exceptions import (
    AccountHasOpenDraftError,
    AccountHasUploadsError,
    IncompleteOpeningBalanceError,
    UnknownAccountProductError,
)
from app.models import Account, Transaction, UploadBatch, User
from app.schemas import AccountCreate, AccountUpdate
from app.services.institution_parser import products_for
from app.services.ownership import owned_account
from app.services.upload_service import open_draft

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
    user: User,
    data: AccountCreate,
) -> Account:
    """Create an account, with its Opening Balance when one is stated.

    The name is the owner's label and may repeat, so nothing here can clash.
    """
    started = time.perf_counter()
    # user_id comes from contextvars (bound by get_current_user).
    logger.info(
        "account.create.started",
        name=data.name,
        institution=str(data.institution),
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
        raise UnknownAccountProductError(
            product=data.product,
            institution=str(data.institution),
            known_products=sorted(known_products),
        )

    # Both halves or neither: an amount with no date has nothing to anchor it
    # to, and a date with no amount anchors nothing. Checked here rather than
    # in the schema so the refusal carries its own stable code instead of the
    # generic request-validation one.
    opening_amount = data.opening_balance
    opening_date = data.opening_balance_date
    if (opening_amount is None) != (opening_date is None):
        raise IncompleteOpeningBalanceError(
            has_amount=opening_amount is not None,
            has_date=opening_date is not None,
        )

    new_account = Account(
        user_id=user.id,
        name=data.name,
        institution=data.institution,
        aliases=data.aliases,
        currency=data.currency,
        product=data.product,
    )
    session.add(new_account)

    # Flushed before the opening transaction is built: the primary key is a
    # Python-side column default, so `new_account.id` is still None until the
    # INSERT is emitted, and the transaction's FK would be too.
    await session.flush()
    if opening_amount is not None and opening_date is not None:
        session.add(
            build_opening_transaction(
                account_id=new_account.id,
                amount=opening_amount,
                # Midnight: balances are answered at end-of-day granularity,
                # so the anchor is in effect for the whole of its own day.
                applies_from=datetime.combine(opening_date, time_of_day.min),
            )
        )
    await session.commit()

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


async def update_account(
    session: AsyncSession,
    user: User,
    account_id: UUID,
    data: AccountUpdate,
) -> Account:
    """Apply a partial update. Raises AccountNotFoundError if there is none.

    `is_active: false` closes the Account, refused while it has an open
    Draft; `true` reopens it.
    """
    started = time.perf_counter()
    payload = data.model_dump(exclude_none=True)
    changed_fields = sorted(payload)
    logger.info("account.update.started", fields=changed_fields)

    account = await owned_account(session, user, account_id, for_update=True)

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

    if payload.get("is_active") is False:
        draft = await open_draft(session, account_id)
        if draft is not None:
            raise AccountHasOpenDraftError(batch_id=str(draft.id))

    for key, value in payload.items():
        setattr(account, key, value)

    await session.commit()
    await session.refresh(account)
    logger.info(
        "account.updated",
        fields=changed_fields,
        is_active=account.is_active,
        duration_ms=elapsed_ms(started),
    )
    return account


async def delete_account(
    session: AsyncSession, user: User, account_id: UUID
) -> None:
    """Delete an Account created by mistake, Opening Balance and all.

    Refused once the Account has any Upload Batch, draft or confirmed.
    Discarding a Draft deletes its Batch, so a trial upload that was thrown
    away does not count.
    """
    started = time.perf_counter()
    logger.info("account.delete.started")
    account = await owned_account(session, user, account_id, for_update=True)

    uploaded = await session.execute(
        select(UploadBatch.id)
        .where(UploadBatch.account_id == account_id)
        .limit(1)
    )
    if uploaded.scalar_one_or_none() is not None:
        raise AccountHasUploadsError(account_id=str(account_id))

    # Only the Opening Balance, the one row an Account without uploads can
    # hold. Anything else would be history this function must not touch: the
    # foreign key then fails the delete loudly instead of losing it.
    await session.execute(
        delete(Transaction).where(
            Transaction.account_id == account_id,
            Transaction.transaction_type == TransactionType.OPENING_BALANCE,
        )
    )
    await session.delete(account)
    await session.commit()
    logger.info("account.deleted", duration_ms=elapsed_ms(started))
