from app.api.v1.accounts import router as user_accounts
from app.api.v1.auth import router as auth_router
from app.api.v1.balances import router as balances_router
from app.api.v1.categories import router as categories_router
from app.api.v1.category_groups import router as category_groups_router
from app.api.v1.institutions import router as institutions_router
from app.api.v1.reimbursements import router as reimbursements_router
from app.api.v1.statistics import router as statistics_router
from app.api.v1.transactions import router as transactions_router
from app.api.v1.upload import router as upload_files_router
from app.api.v1.users import router as user_router

__all__ = [
    "user_router",
    "auth_router",
    "user_accounts",
    "institutions_router",
    "balances_router",
    "upload_files_router",
    "transactions_router",
    "categories_router",
    "category_groups_router",
    "reimbursements_router",
    "statistics_router",
]
