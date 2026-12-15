from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from src.api.dependencies import get_current_user_id, get_repository, require_admin_user
from src.api.schemas import (
    BookResponse,
    MergeWorksRequest,
    PaginatedResponse,
    WorkRankingResponse,
    WorkResponse,
)
from src.core.interfaces import DEFAULT_PAGE_LIMIT, MAX_PAGE_LIMIT, BookRepository
from src.core.models import User

router = APIRouter(prefix="/api/works", tags=["works"])

RepositoryDep = Annotated[BookRepository, Depends(get_repository)]
UserIdDep = Annotated[str, Depends(get_current_user_id)]
AdminUserDep = Annotated[User, Depends(require_admin_user)]


@router.get("", response_model=PaginatedResponse[WorkResponse])
def list_works(
    repository: RepositoryDep,
    user_id: UserIdDep,
    q: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[WorkResponse]:
    items, total = repository.query_works(q=q, user_id=user_id, limit=limit, offset=offset)
    return PaginatedResponse[WorkResponse](
        items=[WorkResponse.from_domain(work) for work in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/rankings", response_model=PaginatedResponse[WorkRankingResponse])
def list_work_rankings(
    repository: RepositoryDep,
    user_id: UserIdDep,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[WorkRankingResponse]:
    items, total = repository.query_user_work_rankings(user_id, limit=limit, offset=offset)
    return PaginatedResponse[WorkRankingResponse](
        items=[WorkRankingResponse.from_domain(ranking) for ranking in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{work_id}/editions", response_model=list[BookResponse])
def list_work_editions(
    work_id: int,
    repository: RepositoryDep,
    user_id: UserIdDep,
    tracked_only: Annotated[bool, Query()] = False,
) -> list[BookResponse]:
    if work_id <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Work ID must be a positive integer.",
        )
    work = repository.get_work_by_id(work_id)
    if work is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Work {work_id} not found.",
        )
    visible_editions = repository.get_work_editions(work_id, user_id=user_id)
    if not visible_editions and repository.get_work_editions(work_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Work {work_id} not found.",
        )
    editions = (
        repository.get_work_editions(work_id, user_id=user_id, tracked_only=True)
        if tracked_only
        else visible_editions
    )
    return [BookResponse.from_domain(book) for book in editions]


@router.post("/merge", response_model=WorkResponse)
def merge_works(
    payload: MergeWorksRequest,
    repository: RepositoryDep,
    _admin_user: AdminUserDep,
) -> WorkResponse:
    try:
        merged = repository.merge_works(payload.source_work_id, payload.target_work_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return WorkResponse.from_domain(merged)
