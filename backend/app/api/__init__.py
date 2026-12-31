from fastapi import APIRouter

from app.schemas import ErrorResponse

from .v1 import (
    auth_router,
    balances_router,
    categories_router,
    category_groups_router,
    institutions_router,
    reimbursements_router,
    statistics_router,
    transactions_router,
    upload_files_router,
    user_accounts,
    user_router,
)

# Every version-1 router hangs off this one; `app.main` mounts it once under
# the version prefix, so a router added here cannot miss the prefix.
#
# Every error any endpoint returns is the one envelope (`errors.py`), so it is
# declared here once, as the `default` response of every operation: a router
# added here documents it too. Declaring it also stops FastAPI from adding
# its own 422 `HTTPValidationError` schema, which the API never sends: the
# validation handler answers with the envelope as well.
v1_router = APIRouter(
    responses={
        "default": {
            "model": ErrorResponse,
            "description": "Any error: the envelope with a stable `code`.",
        }
    }
)
for _router in (
    user_router,
    auth_router,
    user_accounts,
    institutions_router,
    balances_router,
    upload_files_router,
    transactions_router,
    categories_router,
    category_groups_router,
    reimbursements_router,
    statistics_router,
):
    v1_router.include_router(_router)

__all__ = ["v1_router"]
