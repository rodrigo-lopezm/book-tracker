from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Response, status

from src.api.dependencies import get_current_user_id, get_repository
from src.api.schemas import (
    CreateShelfRequest,
    PatchShelfRequest,
    ShelfResponse,
    ShelvesListResponse,
)
from src.core.errors import ShelfAlreadyExistsError
from src.core.interfaces import UNSET, BookRepository
from src.core.validators import MAX_DB_ID

router = APIRouter(prefix="/api/shelves", tags=["shelves"])

RepositoryDep = Annotated[BookRepository, Depends(get_repository)]
UserIdDep = Annotated[str, Depends(get_current_user_id)]
ShelfIdPath = Annotated[int, Path(ge=1, le=MAX_DB_ID)]


@router.get("", response_model=ShelvesListResponse)
def list_shelves(
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> ShelvesListResponse:
    shelves = repository.list_shelves(user_id)
    return ShelvesListResponse(items=[ShelfResponse.from_domain(shelf) for shelf in shelves])


@router.post("", response_model=ShelfResponse, status_code=status.HTTP_201_CREATED)
def create_shelf(
    payload: CreateShelfRequest,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> ShelfResponse:
    try:
        shelf = repository.create_shelf(
            user_id,
            name=payload.name,
            color=payload.color,
        )
    except ShelfAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    return ShelfResponse.from_domain(shelf)


@router.patch("/{shelf_id}", response_model=ShelfResponse)
def update_shelf(
    shelf_id: ShelfIdPath,
    payload: PatchShelfRequest,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> ShelfResponse:
    fields = payload.model_fields_set
    try:
        updated = repository.update_shelf(
            user_id,
            shelf_id,
            name=payload.name if "name" in fields and payload.name is not None else UNSET,
            color=payload.color if "color" in fields else UNSET,
        )
    except ShelfAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Custom shelf {shelf_id} not found.",
        )
    return ShelfResponse.from_domain(updated)


@router.delete("/{shelf_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_shelf(
    shelf_id: ShelfIdPath,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> Response:
    deleted = repository.delete_shelf(user_id, shelf_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Custom shelf {shelf_id} not found.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
