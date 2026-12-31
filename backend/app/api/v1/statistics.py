from datetime import date
from typing import Annotated

from fastapi import Depends, Query
from fastapi.routing import APIRouter

from app.api.dependencies import get_current_user, get_today
from app.core import AsyncSession, get_session
from app.models import User
from app.schemas import StatisticsQuery, StatisticsResponse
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
