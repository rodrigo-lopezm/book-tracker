from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from src.api.dependencies import (
    get_current_user_id,
    get_repository,
    require_advanced_analytics_user_id,
)
from src.api.schemas import AnalyticsAdvancedResponse, AnalyticsOverviewResponse
from src.core.analytics import (
    DEFAULT_TOP_N,
    MAX_ANALYTICS_YEAR,
    MAX_TOP_N,
    MIN_ANALYTICS_YEAR,
    build_analytics_advanced,
    build_analytics_overview,
)
from src.core.interfaces import BookRepository

router = APIRouter(prefix="/api/analytics", tags=["analytics"])

RepositoryDep = Annotated[BookRepository, Depends(get_repository)]
UserIdDep = Annotated[str, Depends(get_current_user_id)]
AdvancedAnalyticsUserIdDep = Annotated[str, Depends(require_advanced_analytics_user_id)]


@router.get("/overview", response_model=AnalyticsOverviewResponse)
def get_analytics_overview(
    repository: RepositoryDep,
    user_id: UserIdDep,
    year: Annotated[int | None, Query(ge=MIN_ANALYTICS_YEAR, le=MAX_ANALYTICS_YEAR)] = None,
    top_n: Annotated[int, Query(ge=1, le=MAX_TOP_N)] = DEFAULT_TOP_N,
) -> AnalyticsOverviewResponse:
    entries = repository.list_user_analytics_entries(user_id)
    sessions = repository.list_user_analytics_sessions(user_id)
    overview = build_analytics_overview(entries, sessions, year=year, top_n=top_n)
    return AnalyticsOverviewResponse.from_domain(overview)


@router.get("/advanced", response_model=AnalyticsAdvancedResponse)
def get_analytics_advanced(
    repository: RepositoryDep,
    user_id: AdvancedAnalyticsUserIdDep,
    year: Annotated[int | None, Query(ge=MIN_ANALYTICS_YEAR, le=MAX_ANALYTICS_YEAR)] = None,
    top_n: Annotated[int, Query(ge=1, le=MAX_TOP_N)] = DEFAULT_TOP_N,
) -> AnalyticsAdvancedResponse:
    entries = repository.list_user_analytics_entries(user_id)
    sessions = repository.list_user_analytics_sessions(user_id)
    advanced = build_analytics_advanced(entries, sessions, year=year, top_n=top_n)
    return AnalyticsAdvancedResponse.from_domain(advanced)
