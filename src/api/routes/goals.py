from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status

from src.api.dependencies import get_current_user_id, get_repository
from src.api.routes.analytics import _resolve_reference_today
from src.api.schemas import (
    AnnualGoalProgressResponse,
    ReadingGoalsListResponse,
    UpsertReadingGoalRequest,
)
from src.core.analytics import compute_goal_progress, compute_goals_progress
from src.core.interfaces import BookRepository
from src.core.validators import MAX_GOAL_YEAR, MIN_GOAL_YEAR

router = APIRouter(prefix="/api/goals", tags=["goals"])

RepositoryDep = Annotated[BookRepository, Depends(get_repository)]
UserIdDep = Annotated[str, Depends(get_current_user_id)]
GoalYearPath = Annotated[int, Path(ge=MIN_GOAL_YEAR, le=MAX_GOAL_YEAR)]


@router.get("", response_model=ReadingGoalsListResponse)
def list_reading_goals(
    repository: RepositoryDep,
    user_id: UserIdDep,
    today: Annotated[str | None, Query()] = None,
) -> ReadingGoalsListResponse:
    ref_today = _resolve_reference_today(today)
    goals = repository.list_reading_goals(user_id)
    if not goals:
        return ReadingGoalsListResponse(items=[])
    entries = repository.list_user_analytics_entries(user_id)
    sessions = repository.list_user_analytics_sessions(user_id)
    progress = compute_goals_progress(entries, sessions, goals, today=ref_today)
    return ReadingGoalsListResponse(
        items=[AnnualGoalProgressResponse.from_domain(item) for item in progress]
    )


@router.get("/{year}", response_model=AnnualGoalProgressResponse)
def get_reading_goal(
    year: GoalYearPath,
    repository: RepositoryDep,
    user_id: UserIdDep,
    today: Annotated[str | None, Query()] = None,
) -> AnnualGoalProgressResponse:
    ref_today = _resolve_reference_today(today)
    goal = repository.get_reading_goal(user_id, year)
    entries = repository.list_user_analytics_entries(user_id)
    sessions = repository.list_user_analytics_sessions(user_id)
    progress = compute_goal_progress(entries, sessions, year=year, goal=goal, today=ref_today)
    return AnnualGoalProgressResponse.from_domain(progress)


@router.put("/{year}", response_model=AnnualGoalProgressResponse)
def upsert_reading_goal(
    year: GoalYearPath,
    payload: UpsertReadingGoalRequest,
    repository: RepositoryDep,
    user_id: UserIdDep,
    today: Annotated[str | None, Query()] = None,
) -> AnnualGoalProgressResponse:
    ref_today = _resolve_reference_today(today)
    saved_goal = repository.upsert_reading_goal(
        user_id,
        year,
        target_books=payload.target_books,
        target_pages=payload.target_pages,
        target_listening_minutes=payload.target_listening_minutes,
    )
    entries = repository.list_user_analytics_entries(user_id)
    sessions = repository.list_user_analytics_sessions(user_id)
    progress = compute_goal_progress(entries, sessions, year=year, goal=saved_goal, today=ref_today)
    return AnnualGoalProgressResponse.from_domain(progress)


@router.delete("/{year}", status_code=status.HTTP_204_NO_CONTENT)
def delete_reading_goal(
    year: GoalYearPath,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> Response:
    deleted = repository.delete_reading_goal(user_id, year)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No reading goal found for year {year}.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
