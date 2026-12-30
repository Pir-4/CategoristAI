import time
from dataclasses import dataclass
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
from app.schemas import AccountCreate, AccountUpdate, AliasAgreement, Place
from app.services import alias_service
from app.services.arrangement import place
from app.services.institution_parser import products_for
from app.services.ownership import (
    lock_accounts,
    owned_account,
    owned_accounts,
)
from app.services.upload_service import open_drafts

logger = structlog.get_logger(__name__)

OPENING_BALANCE_MERCHANT = "Opening balance"


@dataclass(frozen=True, slots=True)
class AccountView:
    """An Account with the Draft it has open, if any."""

    account: Account
    draft_batch_id: UUID | None = None


async def list_accounts(session: AsyncSession, user: User) -> list[AccountView]:
    """Every Account this user owns, in the order of `owned_accounts`."""
    accounts = await owned_accounts(session, user)
    drafts = await open_drafts(session, [account.id for account in accounts])
    return [
        AccountView(account, draft_batch_id=drafts.get(account.id))
        for account in accounts
    ]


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
) -> AccountView:
    """Create an account, with its Opening Balance when one is stated.

    Its Aliases apply to the transfers already saved, and the creation is
    refused when one of those is in the way (`alias_service`).
    The name is the owner's label and may repeat, so it never clashes.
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

    # Without Aliases too: a change of another Account's must not run beside
    # this one, or it would miss what is uploaded here next.
    await lock_accounts(session, user)
    if data.aliases:
        await alias_service.apply_aliases(
            session, user, None, data.aliases, agreement=data
        )

    new_account = Account(
        user_id=user.id,
        name=data.name,
        institution=data.institution,
        aliases=data.aliases,
        currency=data.currency,
        product=data.product,
        filing_start=data.filing_start,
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
    return AccountView(new_account)


async def update_account(
    session: AsyncSession,
    user: User,
    account_id: UUID,
    data: AccountUpdate,
) -> AccountView:
    """Apply a partial update. Raises AccountNotFoundError if there is none.

    `is_active: false` closes the Account, refused while it has an open
    Draft; `true` reopens it. New Aliases apply to the transfers already
    saved; when one of those is in the way and `data` does not agree to
    clear its Category, nothing of the edit is written.
    """
    started = time.perf_counter()
    # The agreement goes with the Aliases and is no change to the Account.
    payload = {
        key: value
        for key, value in data.changes().items()
        if key not in AliasAgreement.model_fields
    }
    changed_fields = sorted(payload)
    logger.info("account.update.started", fields=changed_fields)

    aliases = payload.get("aliases")
    if aliases is not None:
        if await alias_service.aliases_change(
            session, user, account_id, aliases
        ):
            await lock_accounts(session, user)
        else:
            # A client may send the list back with every edit. The same
            # names are no change: this Account's own lock is enough.
            aliases = None
            del payload["aliases"]

    account = await owned_account(session, user, account_id, for_update=True)
    draft_id = (await open_drafts(session, [account_id])).get(account_id)
    view = AccountView(account, draft_batch_id=draft_id)

    if not payload:
        # Nothing to apply - skip the commit and the refresh, and do not log
        # this as an update that happened. The fetch above still ran: an
        # unknown id is a 404 however empty the body is.
        logger.info(
            "account.update.skipped",
            reason="nothing_to_change",
            duration_ms=elapsed_ms(started),
        )
        return view

    if payload.get("is_active") is False and draft_id is not None:
        raise AccountHasOpenDraftError(batch_id=str(draft_id))

    if aliases is not None:
        await alias_service.apply_aliases(
            session, user, account_id, aliases, agreement=data
        )
    for key, value in payload.items():
        setattr(account, key, value)

    await session.commit()
    await session.refresh(account)
    logger.info(
        "account.updated",
        fields=sorted(payload),
        is_active=account.is_active,
        duration_ms=elapsed_ms(started),
    )
    return view


async def place_account(
    session: AsyncSession, user: User, account_id: UUID, data: Place
) -> None:
    """Put an Account where the owner wants it in the list."""
    started = time.perf_counter()
    logger.info("account.place.started")
    # All of them, as every one may get a new number.
    await lock_accounts(session, user)
    account = await owned_account(session, user, account_id)
    place(await owned_accounts(session, user), account, data.before_id)
    await session.commit()
    logger.info("account.placed", duration_ms=elapsed_ms(started))


async def delete_account(
    session: AsyncSession, user: User, account_id: UUID
) -> None:
    """Delete an Account created by mistake, Opening Balance and all.

    Refused once the Account has any Upload Batch, draft or confirmed.
    Discarding a Draft deletes its Batch, so a trial upload that was thrown
    away does not count. The transfers only its Aliases made internal become
    external again.
    """
    started = time.perf_counter()
    logger.info("account.delete.started")
    await lock_accounts(session, user)
    account = await owned_account(session, user, account_id, for_update=True)

    uploaded = await session.execute(
        select(UploadBatch.id)
        .where(UploadBatch.account_id == account_id)
        .limit(1)
    )
    if uploaded.scalar_one_or_none() is not None:
        raise AccountHasUploadsError(account_id=str(account_id))

    await alias_service.apply_aliases(session, user, account_id, [])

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
