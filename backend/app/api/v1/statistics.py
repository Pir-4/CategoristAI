from datetime import date
from typing import Annotated

from fastapi import Depends, Query
from fastapi.routing import APIRouter

from app.api.dependencies import get_current_user, get_today
from app.core import AsyncSession, get_session
from app.models import User
from app.schemas import (
    ComparisonQuery,
    ComparisonResponse,
    StatisticsEntriesQuery,
    StatisticsEntryResponse,
    StatisticsQuery,
    StatisticsResponse,
)
from app.services import statistics_service

router = APIRouter(prefix="/statistics", tags=["statistics"])


@router.get("")
async def get_statistics(
    query: Annotated[StatisticsQuery, Query()],
    today: date = Depends(get_today),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> StatisticsResponse:
    """What was earned, spent and put aside in a year, a month or a week, by
    Category and by the months, weeks or days in it, and what is left of it,
    in one currency."""
    return StatisticsResponse.of(
        await statistics_service.read_statistics(session, user, query, today)
    )


@router.get("/entries")
async def get_statistics_entries(
    query: Annotated[StatisticsEntriesQuery, Query()],
    today: date = Depends(get_today),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[StatisticsEntryResponse]:
    """What one figure of the page is made of, the newest first. It adds up to
    the figure, asked for with the same currency and the same things hidden.
    Nothing for a row that is not on the page."""
    return [
        StatisticsEntryResponse.of(entry)
        for entry in await statistics_service.read_entries(
            session, user, query, today
        )
    ]


@router.get("/comparison")
async def get_comparison(
    query: Annotated[ComparisonQuery, Query()],
    today: date = Depends(get_today),
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> ComparisonResponse:
    """What differs in a month from a Typical Month, by Category, and which
    months the Typical Month is made of."""
    return ComparisonResponse.of(
        await statistics_service.read_comparison(session, user, query, today)
    )
