from datetime import date
from uuid import UUID

import structlog
from fastapi import Depends, Query, Response, status
from fastapi.routing import APIRouter

from app.api.dependencies import get_current_user
from app.core import AsyncSession, get_session
from app.models import User
from app.schemas import (
    AccountCreate,
    AccountResponse,
    AccountUpdate,
    AliasPreviewRequest,
    AliasPreviewResponse,
    BalanceResponse,
    LeftToFileResponse,
    OutsideNameUpdate,
    Place,
    ReconciliationResponse,
    TransactionResponse,
    TransferNameResponse,
)
from app.services import (
    account_service,
    alias_service,
    balance_service,
    filing_service,
)

router = APIRouter(prefix="/accounts", tags=["accounts"])


@router.post("")
async def create_account(
    account: AccountCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AccountResponse:
    return AccountResponse.of(
        await account_service.create_account(session, user, account)
    )


@router.get("")
async def get_accounts(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[AccountResponse]:
    """Every account, closed ones included (`is_active: false`), in your
    order. Those with no place yet follow: the main ones before the savings,
    each by name."""
    views = await account_service.list_accounts(session, user)
    return [AccountResponse.of(view) for view in views]


@router.get("/balances")
async def get_balances(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[BalanceResponse]:
    """What every account is confirmed to be worth, in the order of the
    accounts, closed ones included. Each in its own currency, never added up."""
    balances = await balance_service.list_balances(session, user)
    return [BalanceResponse.of(balance) for balance in balances]


@router.get("/left-to-file")
async def get_left_to_file(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[LeftToFileResponse]:
    """How many transactions of every account are left to file, in the order
    of the accounts, closed ones and zeros included. As many as
    `GET /transactions?status=uncategorized` lists for the account."""
    counts = await filing_service.count_left_to_file(session, user)
    return [
        LeftToFileResponse(account_id=account_id, count=count)
        for account_id, count in counts.items()
    ]


@router.post("/aliases/preview")
async def preview_aliases(
    data: AliasPreviewRequest,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AliasPreviewResponse:
    """What giving an account these aliases would change, without changing
    anything. Saving the account decides again for itself."""
    if data.account_id is not None:
        structlog.contextvars.bind_contextvars(account_id=str(data.account_id))
    return await alias_service.preview_aliases(
        session, user, data.account_id, data.aliases
    )


@router.get("/aliases/names")
async def list_transfer_names(
    batch_id: UUID | None = Query(
        default=None,
        description=(
            "Look only at the transfers this upload added, and count only "
            "them. Left out, every statement counts."
        ),
    ),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[TransferNameResponse]:
    """The names your external transfers carry, drafts included, to pick
    aliases from: the most frequent first. One an alias claims is not here."""
    if batch_id is not None:
        structlog.contextvars.bind_contextvars(batch_id=str(batch_id))
    return await alias_service.list_names(session, user, batch_id)


@router.put("/aliases/names", status_code=status.HTTP_204_NO_CONTENT)
async def mark_transfer_name(
    data: OutsideNameUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Say that a name is not one of your accounts, or take that back. Giving
    the name to an account as an alias takes it back too."""
    # The name is in the body and not in the path: paths are logged.
    await alias_service.mark_outside(
        session, user, data.name, is_outside=data.is_outside
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{account_id}/transactions")
async def get_account_transactions(
    account_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[TransactionResponse]:
    """The account's confirmed history, the last payment made first, whenever
    the bank booked it: what its balance is counted from, and the reverted
    transactions, which count in no figure. A draft's rows are not here until
    it is confirmed."""
    structlog.contextvars.bind_contextvars(account_id=str(account_id))
    history = await balance_service.account_history(session, user, account_id)
    return [TransactionResponse.model_validate(each) for each in history]


@router.patch("/{account_id}")
async def update_account(
    account_id: UUID,
    data: AccountUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AccountResponse:
    structlog.contextvars.bind_contextvars(account_id=str(account_id))
    return AccountResponse.of(
        await account_service.update_account(session, user, account_id, data)
    )


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    account_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Undo an account created by mistake, its Opening Balance included.
    Refused once a statement was uploaded to it: close it instead."""
    structlog.contextvars.bind_contextvars(account_id=str(account_id))
    await account_service.delete_account(session, user, account_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{account_id}/balance")
async def get_balance(
    account_id: UUID,
    as_of: date | None = Query(
        default=None,
        description=(
            "End of this day. Everything completed on it counts, everything "
            "after it does not. Day granularity because the savings export "
            "carries no time of day."
        ),
    ),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> BalanceResponse:
    """What this account is confirmed to be worth. Draft rows are excluded."""
    structlog.contextvars.bind_contextvars(account_id=str(account_id))
    balance = await balance_service.get_account_balance(
        session, user, account_id, as_of=as_of
    )
    return BalanceResponse.of(balance)


@router.get("/{account_id}/reconciliations")
async def get_reconciliations(
    account_id: UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[ReconciliationResponse]:
    """How long this account has been agreeing with the bank, newest first."""
    structlog.contextvars.bind_contextvars(account_id=str(account_id))
    records = await balance_service.reconciliation_history(
        session, user, account_id
    )
    return [ReconciliationResponse.model_validate(r) for r in records]


@router.put("/{account_id}/place", status_code=status.HTTP_204_NO_CONTENT)
async def place_account(
    account_id: UUID,
    data: Place,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Put an account in its place in your list, closed ones included."""
    structlog.contextvars.bind_contextvars(account_id=str(account_id))
    await account_service.place_account(session, user, account_id, data)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
