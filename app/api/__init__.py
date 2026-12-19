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

v1_routers = [
    user_router,
    auth_router,
    user_accounts,
    balances_router,
    upload_files_router,
    transactions_router,
    categories_router,
    reimbursements_router,
]

__all__ = ["v1_routers"]
