from fastapi import APIRouter

from .v1 import (
    auth_router,
    balances_router,
    categories_router,
    reimbursements_router,
    transactions_router,
    upload_files_router,
    user_accounts,
    user_router,
)

# Every version-1 router hangs off this one; `app.main` mounts it once under
# the version prefix, so a router added here cannot miss the prefix.
v1_router = APIRouter()
for _router in (
    user_router,
    auth_router,
    user_accounts,
    balances_router,
    upload_files_router,
    transactions_router,
    categories_router,
    reimbursements_router,
):
    v1_router.include_router(_router)

__all__ = ["v1_router"]
