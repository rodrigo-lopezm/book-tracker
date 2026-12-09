from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status

from src.api.dependencies import get_current_user_id, get_external_provider, get_repository
from src.api.schemas import (
    LinkEditionWorkRequest,
    TrackBookRequest,
    UpdateUserBookRequest,
    UserBookResponse,
    WorkResponse,
)
from src.core.interfaces import BookProvider
from src.core.models import Book
from src.core.normalizers import normalize_book
from src.core.utils import to_isbn13, validate_isbn
from src.infrastructure.database import SQLiteBookRepository

router = APIRouter(prefix="/api/books", tags=["books"])

RepositoryDep = Annotated[SQLiteBookRepository, Depends(get_repository)]
ProviderDep = Annotated[BookProvider, Depends(get_external_provider)]
UserIdDep = Annotated[str, Depends(get_current_user_id)]


def _require_valid_isbn(isbn: str) -> str:
    if not validate_isbn(isbn):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid ISBN: {isbn!r}. Expected a valid ISBN-10 or ISBN-13.",
        )
    return to_isbn13(isbn)


@router.get("", response_model=list[UserBookResponse])
def list_books(
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> list[UserBookResponse]:
    return [UserBookResponse.from_domain(item) for item in repository.list_user_books(user_id)]


@router.get("/{isbn}", response_model=UserBookResponse)
def get_book(
    isbn: str,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> UserBookResponse:
    canonical_isbn = _require_valid_isbn(isbn)
    record = repository.get_user_book_by_isbn(user_id, canonical_isbn)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tracked book not found for ISBN {canonical_isbn}.",
        )
    return UserBookResponse.from_domain(record)


@router.post("", response_model=UserBookResponse, status_code=status.HTTP_201_CREATED)
def track_book(
    payload: TrackBookRequest,
    response: Response,
    repository: RepositoryDep,
    external_provider: ProviderDep,
    user_id: UserIdDep,
) -> UserBookResponse:
    canonical_isbn = payload.isbn
    existing_catalog_book = repository.get_book_by_isbn(canonical_isbn)
    if existing_catalog_book is not None:
        book_id = repository.save_book(existing_catalog_book)
    else:
        fetched = external_provider.get_by_isbn(canonical_isbn)
        if fetched is not None:
            if not validate_isbn(fetched.isbn) or to_isbn13(fetched.isbn) != canonical_isbn:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="External book provider returned a mismatched ISBN.",
                )
            book_id = repository.save_book(normalize_book(fetched))
        elif payload.title and payload.title.strip():
            manual_book = normalize_book(
                Book(
                    isbn=canonical_isbn,
                    title=payload.title,
                    authors=list(payload.authors or []),
                    genres=payload.genres,
                    publish_date=payload.publish_date,
                    language=payload.language,
                    publisher=payload.publisher,
                    cover_url=payload.cover_url,
                )
            )
            book_id = repository.save_book(manual_book)
        else:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=(
                    f"Book not found for ISBN {canonical_isbn} in local catalog or external "
                    "providers. Provide a 'title' to save it manually."
                ),
            )

    already_tracked = repository.get_user_book_by_isbn(user_id, canonical_isbn) is not None
    repository.save_user_book(
        user_id=user_id,
        book_id=book_id,
        status=payload.status,
        rating=payload.rating,
        rereads=payload.rereads,
        notes=payload.notes,
        read_date=payload.read_date,
    )
    saved = repository.get_user_book_by_isbn(user_id, canonical_isbn)
    if saved is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Saved reading record could not be reloaded.",
        )

    response.status_code = status.HTTP_200_OK if already_tracked else status.HTTP_201_CREATED
    return UserBookResponse.from_domain(saved)


@router.put("/{isbn}", response_model=UserBookResponse)
def update_book(
    isbn: str,
    payload: UpdateUserBookRequest,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> UserBookResponse:
    canonical_isbn = _require_valid_isbn(isbn)
    updated = repository.update_user_book(
        user_id=user_id,
        isbn=canonical_isbn,
        status=payload.status,
        rating=payload.rating,
        rereads=payload.rereads,
        notes=payload.notes,
        read_date=payload.read_date,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tracked book not found for ISBN {canonical_isbn}.",
        )
    return UserBookResponse.from_domain(updated)


@router.delete("/{isbn}", status_code=status.HTTP_204_NO_CONTENT)
def delete_book(
    isbn: str,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> Response:
    canonical_isbn = _require_valid_isbn(isbn)
    deleted = repository.delete_user_book(user_id, canonical_isbn)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tracked book not found for ISBN {canonical_isbn}.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/{isbn}/work", response_model=WorkResponse)
def link_edition_work(
    isbn: str,
    payload: LinkEditionWorkRequest,
    repository: RepositoryDep,
) -> WorkResponse:
    canonical_isbn = _require_valid_isbn(isbn)
    try:
        repository.link_edition_to_work(canonical_isbn, payload.work_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    work = repository.get_work_by_id(payload.work_id)
    if work is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Work {payload.work_id} not found.",
        )
    return WorkResponse.from_domain(work)
