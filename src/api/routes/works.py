from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from src.api.dependencies import get_current_user_id, get_repository
from src.api.schemas import (
    BookResponse,
    MergeWorksRequest,
    WorkRankingResponse,
    WorkResponse,
)
from src.infrastructure.database import SQLiteBookRepository

router = APIRouter(prefix="/api/works", tags=["works"])

RepositoryDep = Annotated[SQLiteBookRepository, Depends(get_repository)]
UserIdDep = Annotated[str, Depends(get_current_user_id)]


@router.get("", response_model=list[WorkResponse])
def list_works(repository: RepositoryDep) -> list[WorkResponse]:
    return [WorkResponse.from_domain(work) for work in repository.list_works()]


@router.get("/rankings", response_model=list[WorkRankingResponse])
def list_work_rankings(
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> list[WorkRankingResponse]:
    return [
        WorkRankingResponse.from_domain(ranking)
        for ranking in repository.list_user_work_rankings(user_id)
    ]


@router.get("/{work_id}/editions", response_model=list[BookResponse])
def list_work_editions(
    work_id: int,
    repository: RepositoryDep,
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
    return [BookResponse.from_domain(book) for book in repository.get_work_editions(work_id)]


@router.post("/merge", response_model=WorkResponse)
def merge_works(
    payload: MergeWorksRequest,
    repository: RepositoryDep,
) -> WorkResponse:
    try:
        merged = repository.merge_works(payload.source_work_id, payload.target_work_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return WorkResponse.from_domain(merged)
