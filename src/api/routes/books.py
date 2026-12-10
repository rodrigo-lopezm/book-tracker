from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from src.api.dependencies import get_current_user_id, get_external_provider, get_repository
from src.api.schemas import (
    LinkEditionWorkRequest,
    PaginatedResponse,
    PatchUserBookRequest,
    TrackBookRequest,
    UpdateUserBookRequest,
    UserBookResponse,
    WorkResponse,
)
from src.core.interfaces import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    UNSET,
    BookProvider,
    BookRepository,
    SortDirection,
    UserBookSortField,
)
from src.core.models import Book
from src.core.normalizers import normalize_book
from src.core.utils import to_isbn13, validate_isbn
from src.core.validators import (
    validate_book_format,
    validate_literary_form,
    validate_reading_status,
)

router = APIRouter(prefix="/api/books", tags=["books"])

RepositoryDep = Annotated[BookRepository, Depends(get_repository)]
ProviderDep = Annotated[BookProvider, Depends(get_external_provider)]
UserIdDep = Annotated[str, Depends(get_current_user_id)]


def _require_valid_isbn(isbn: str) -> str:
    if not validate_isbn(isbn):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid ISBN: {isbn!r}. Expected a valid ISBN-10 or ISBN-13.",
        )
    return to_isbn13(isbn)


@router.get("", response_model=PaginatedResponse[UserBookResponse])
def list_books(
    repository: RepositoryDep,
    user_id: UserIdDep,
    q: Annotated[str | None, Query()] = None,
    title: Annotated[str | None, Query()] = None,
    author: Annotated[str | None, Query()] = None,
    genre: Annotated[str | None, Query()] = None,
    book_status: Annotated[str | None, Query(alias="status")] = None,
    min_rating: Annotated[int | None, Query(ge=0, le=10)] = None,
    language: Annotated[str | None, Query()] = None,
    literary_form: Annotated[str | None, Query()] = None,
    book_format: Annotated[str | None, Query(alias="format")] = None,
    sort_by: Annotated[UserBookSortField, Query()] = "title",
    sort_dir: Annotated[SortDirection, Query()] = "asc",
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_LIMIT)] = DEFAULT_PAGE_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PaginatedResponse[UserBookResponse]:
    validated_status: str | None = None
    if book_status is not None and book_status.strip():
        try:
            validated_status = validate_reading_status(book_status)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

    validated_literary_form: str | None = None
    if literary_form is not None and literary_form.strip():
        try:
            validated_literary_form = validate_literary_form(literary_form)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

    validated_format: str | None = None
    if book_format is not None and book_format.strip():
        try:
            validated_format = validate_book_format(book_format)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

    items, total = repository.query_user_books(
        user_id,
        q=q,
        title=title,
        author=author,
        genre=genre,
        status=validated_status,
        min_rating=min_rating,
        language=language,
        literary_form=validated_literary_form,
        book_format=validated_format,
        sort_by=sort_by,
        sort_dir=sort_dir,
        limit=limit,
        offset=offset,
    )
    return PaginatedResponse[UserBookResponse](
        items=[UserBookResponse.from_domain(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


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
            if (
                fetched.isbn is None
                or not validate_isbn(fetched.isbn)
                or to_isbn13(fetched.isbn) != canonical_isbn
            ):
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="External book provider returned a mismatched ISBN.",
                )
            normalized_fetched = normalize_book(fetched)
            if normalized_fetched.literary_form is None and payload.literary_form is not None:
                normalized_fetched.literary_form = payload.literary_form
            if normalized_fetched.format is None and payload.format is not None:
                normalized_fetched.format = payload.format
            if normalized_fetched.page_count is None and payload.page_count is not None:
                normalized_fetched.page_count = payload.page_count
            if normalized_fetched.duration_minutes is None and payload.duration_minutes is not None:
                normalized_fetched.duration_minutes = payload.duration_minutes
            book_id = repository.save_book(normalize_book(normalized_fetched))
        elif payload.title and payload.title.strip():
            manual_book = normalize_book(
                Book(
                    isbn=canonical_isbn,
                    title=payload.title,
                    authors=list(payload.authors or []),
                    genres=payload.genres,
                    publish_date=payload.publish_date,
                    literary_form=payload.literary_form,
                    format=payload.format,
                    page_count=payload.page_count,
                    duration_minutes=payload.duration_minutes,
                    language=payload.language,
                    publisher=payload.publisher,
                    cover_url=payload.cover_url,
                    source="manual",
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
    if already_tracked:
        fields = payload.model_fields_set
        saved = repository.patch_user_book(
            user_id=user_id,
            isbn=canonical_isbn,
            status=payload.status if "status" in fields else UNSET,
            rating=payload.rating if "rating" in fields else UNSET,
            rereads=payload.rereads if "rereads" in fields else UNSET,
            notes=payload.notes if "notes" in fields else UNSET,
            read_date=payload.read_date if "read_date" in fields else UNSET,
        )
    else:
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


@router.patch("/{isbn}", response_model=UserBookResponse)
def patch_book(
    isbn: str,
    payload: PatchUserBookRequest,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> UserBookResponse:
    canonical_isbn = _require_valid_isbn(isbn)
    fields = payload.model_fields_set
    updated = repository.patch_user_book(
        user_id=user_id,
        isbn=canonical_isbn,
        status=payload.status if "status" in fields and payload.status is not None else UNSET,
        rating=payload.rating if "rating" in fields else UNSET,
        rereads=payload.rereads if "rereads" in fields and payload.rereads is not None else UNSET,
        notes=payload.notes if "notes" in fields else UNSET,
        read_date=payload.read_date if "read_date" in fields else UNSET,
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
