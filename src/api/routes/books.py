from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status

from src.api.cloud import CloudConfig
from src.api.dependencies import (
    get_cloud_config,
    get_current_user_id,
    get_external_provider,
    get_repository,
    require_admin_user,
)
from src.api.schemas import (
    BookLookupResponse,
    BookResponse,
    CommunitySuggestionsResponse,
    CreateReadingSessionRequest,
    LinkEditionWorkRequest,
    PaginatedResponse,
    PatchBookEditionRequest,
    PatchUserBookRequest,
    ReadingProgressResponse,
    ReadingSessionCreateResponse,
    ReadingSessionResponse,
    ReadingSessionsListResponse,
    TrackBookRequest,
    UpdateUserBookRequest,
    UserBookResponse,
    WorkResponse,
)
from src.core.consensus import compute_community_suggestions
from src.core.errors import ProviderUnavailableError
from src.core.interfaces import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    UNSET,
    BookProvider,
    BookRepository,
    SortDirection,
    UserBookSortField,
)
from src.core.models import Book, User
from src.core.normalizers import normalize_book
from src.core.utils import to_isbn13, validate_isbn
from src.core.validators import (
    MAX_DB_ID,
    MAX_PAGE_OFFSET,
    validate_book_format,
    validate_literary_form,
    validate_reading_status,
)

router = APIRouter(prefix="/api/books", tags=["books"])

RepositoryDep = Annotated[BookRepository, Depends(get_repository)]
ProviderDep = Annotated[BookProvider, Depends(get_external_provider)]
UserIdDep = Annotated[str, Depends(get_current_user_id)]
AdminUserDep = Annotated[User, Depends(require_admin_user)]
CloudConfigDep = Annotated[CloudConfig, Depends(get_cloud_config)]
RecordIdPath = Annotated[int, Path(ge=1, le=MAX_DB_ID)]
SessionIdPath = Annotated[int, Path(ge=1, le=MAX_DB_ID)]


def _enforce_cloud_book_quota(
    repository: BookRepository,
    user_id: str,
    cloud_config: CloudConfig,
) -> None:
    if not cloud_config.official_cloud_mode:
        return
    user = repository.get_user_by_id(user_id)
    max_books = cloud_config.max_books_for_user(user)
    if max_books is None:
        return
    tracked_count = repository.count_user_books(user_id)
    if tracked_count >= max_books:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Free cloud library limit ({max_books} tracked books) reached. "
                "Support Leafline for unlimited cloud storage, or self-host for free."
            ),
        )


def _require_valid_isbn(isbn: str) -> str:
    if not validate_isbn(isbn):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid ISBN: {isbn!r}. Expected a valid ISBN-10 or ISBN-13.",
        )
    return to_isbn13(isbn)


def _fetch_verified_external_book(
    external_provider: BookProvider, canonical_isbn: str
) -> Book | None:
    fetched = external_provider.get_by_isbn(canonical_isbn)
    if fetched is None:
        return None
    if (
        fetched.isbn is None
        or not validate_isbn(fetched.isbn)
        or to_isbn13(fetched.isbn) != canonical_isbn
    ):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="External book provider returned a mismatched ISBN.",
        )
    return normalize_book(fetched)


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
    offset: Annotated[int, Query(ge=0, le=MAX_PAGE_OFFSET)] = 0,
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


@router.get("/lookup/{isbn}", response_model=BookLookupResponse)
def lookup_book(
    isbn: str,
    repository: RepositoryDep,
    external_provider: ProviderDep,
    user_id: UserIdDep,
) -> BookLookupResponse:
    canonical_isbn = _require_valid_isbn(isbn)
    existing_record = repository.get_user_book_by_isbn(user_id, canonical_isbn)
    local_book = repository.get_book_by_isbn(canonical_isbn)
    if local_book is not None:
        return BookLookupResponse(
            book=BookResponse.from_domain(local_book),
            in_local_catalog=True,
            already_tracked=existing_record is not None,
            existing_record=(
                UserBookResponse.from_domain(existing_record)
                if existing_record is not None
                else None
            ),
        )

    try:
        fetched = _fetch_verified_external_book(external_provider, canonical_isbn)
    except ProviderUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"External catalog lookup is temporarily unavailable ({exc}) "
                "Please try again shortly or enter the book manually."
            ),
        ) from exc
    if fetched is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=(
                f"Book not found for ISBN {canonical_isbn} in local catalog or external providers."
            ),
        )

    return BookLookupResponse(
        book=BookResponse.from_domain(fetched),
        in_local_catalog=False,
        already_tracked=existing_record is not None,
        existing_record=(
            UserBookResponse.from_domain(existing_record) if existing_record is not None else None
        ),
    )


@router.get("/records/{record_id}", response_model=UserBookResponse)
def get_book_record(
    record_id: RecordIdPath,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> UserBookResponse:
    record = repository.get_user_book_by_id(user_id, record_id)
    if record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tracked book record {record_id} not found.",
        )
    return UserBookResponse.from_domain(record)


@router.put("/records/{record_id}", response_model=UserBookResponse)
def update_book_record(
    record_id: RecordIdPath,
    payload: UpdateUserBookRequest,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> UserBookResponse:
    updated = repository.update_user_book_by_id(
        user_id=user_id,
        record_id=record_id,
        status=payload.status,
        rating=payload.rating,
        rereads=payload.rereads,
        notes=payload.notes,
        read_date=payload.read_date,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tracked book record {record_id} not found.",
        )
    return UserBookResponse.from_domain(updated)


@router.patch("/records/{record_id}", response_model=UserBookResponse)
def patch_book_record(
    record_id: RecordIdPath,
    payload: PatchUserBookRequest,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> UserBookResponse:
    fields = payload.model_fields_set
    updated = repository.patch_user_book_by_id(
        user_id=user_id,
        record_id=record_id,
        status=payload.status if "status" in fields and payload.status is not None else UNSET,
        rating=payload.rating if "rating" in fields else UNSET,
        rereads=payload.rereads if "rereads" in fields and payload.rereads is not None else UNSET,
        notes=payload.notes if "notes" in fields else UNSET,
        read_date=payload.read_date if "read_date" in fields else UNSET,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tracked book record {record_id} not found.",
        )
    return UserBookResponse.from_domain(updated)


@router.patch("/records/{record_id}/edition", response_model=UserBookResponse)
def patch_book_edition_record(
    record_id: RecordIdPath,
    payload: PatchBookEditionRequest,
    repository: RepositoryDep,
    user_id: UserIdDep,
    cloud_config: CloudConfigDep,
) -> UserBookResponse:
    fields = payload.model_fields_set
    updated = repository.patch_book_edition_by_record_id(
        user_id=user_id,
        record_id=record_id,
        book_format=payload.format if "format" in fields else UNSET,
        language=payload.language if "language" in fields else UNSET,
        page_count=payload.page_count if "page_count" in fields else UNSET,
        duration_minutes=payload.duration_minutes if "duration_minutes" in fields else UNSET,
        publisher=payload.publisher if "publisher" in fields else UNSET,
        publish_date=payload.publish_date if "publish_date" in fields else UNSET,
        cover_url=payload.cover_url if "cover_url" in fields else UNSET,
        literary_form=payload.literary_form if "literary_form" in fields else UNSET,
        genres=payload.genres if "genres" in fields else UNSET,
        isolate_user_override=cloud_config.official_cloud_mode,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tracked book record {record_id} not found.",
        )
    return UserBookResponse.from_domain(updated)


@router.delete("/records/{record_id}/edition-override", response_model=UserBookResponse)
def reset_book_edition_override(
    record_id: RecordIdPath,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> UserBookResponse:
    updated = repository.delete_user_book_override_by_record_id(user_id, record_id)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tracked book record {record_id} not found.",
        )
    return UserBookResponse.from_domain(updated)


@router.get(
    "/records/{record_id}/community-suggestions",
    response_model=CommunitySuggestionsResponse,
)
def get_book_community_suggestions(
    record_id: RecordIdPath,
    repository: RepositoryDep,
    user_id: UserIdDep,
    cloud_config: CloudConfigDep,
) -> CommunitySuggestionsResponse:
    if repository.get_user_book_by_id(user_id, record_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tracked book record {record_id} not found.",
        )
    if not cloud_config.official_cloud_mode:
        return CommunitySuggestionsResponse(
            record_id=record_id,
            quorum=cloud_config.consensus_quorum,
            suggestions=[],
        )
    consensus_inputs = repository.get_edition_consensus_inputs(user_id, record_id)
    if consensus_inputs is None:
        return CommunitySuggestionsResponse(
            record_id=record_id,
            quorum=cloud_config.consensus_quorum,
            suggestions=[],
        )
    current_book, overrides = consensus_inputs
    result = compute_community_suggestions(
        current_book,
        overrides,
        quorum=cloud_config.consensus_quorum,
    )
    return CommunitySuggestionsResponse.from_domain(record_id=record_id, result=result)


@router.delete("/records/{record_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_book_record(
    record_id: RecordIdPath,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> Response:
    deleted = repository.delete_user_book_by_id(user_id, record_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tracked book record {record_id} not found.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/records/{record_id}/sessions", response_model=ReadingSessionsListResponse)
def list_book_sessions(
    record_id: RecordIdPath,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> ReadingSessionsListResponse:
    result = repository.list_reading_sessions(user_id, record_id)
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tracked book record {record_id} not found.",
        )
    sessions, record = result
    progress = (
        ReadingProgressResponse.from_domain(record.progress)
        if record.progress is not None
        else ReadingProgressResponse()
    )
    return ReadingSessionsListResponse(
        items=[ReadingSessionResponse.from_domain(session) for session in sessions],
        progress=progress,
    )


@router.post(
    "/records/{record_id}/sessions",
    response_model=ReadingSessionCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_book_session(
    record_id: RecordIdPath,
    payload: CreateReadingSessionRequest,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> ReadingSessionCreateResponse:
    result = repository.add_reading_session(
        user_id,
        record_id,
        session_date=payload.session_date,
        pages_read=payload.pages_read,
        current_page=payload.current_page,
        duration_minutes=payload.duration_minutes,
        current_chapter=payload.current_chapter,
        notes=payload.notes,
    )
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tracked book record {record_id} not found.",
        )
    session, updated_record = result
    return ReadingSessionCreateResponse(
        session=ReadingSessionResponse.from_domain(session),
        record=UserBookResponse.from_domain(updated_record),
    )


@router.delete(
    "/records/{record_id}/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_book_session(
    record_id: RecordIdPath,
    session_id: SessionIdPath,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> Response:
    deleted = repository.delete_reading_session(user_id, record_id, session_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Reading session {session_id} not found for record {record_id}.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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
    cloud_config: CloudConfigDep,
) -> UserBookResponse:
    canonical_isbn = payload.isbn
    if canonical_isbn is None:
        _enforce_cloud_book_quota(repository, user_id, cloud_config)
        assert payload.title is not None  # Enforced by TrackBookRequest model validator.
        manual_book = normalize_book(
            Book(
                isbn=None,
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
                created_by_user_id=user_id,
            ),
            preserve_explicit_broad=True,
        )
        book_id = repository.save_book(manual_book)
        record_id = repository.save_user_book(
            user_id=user_id,
            book_id=book_id,
            status=payload.status,
            rating=payload.rating,
            rereads=payload.rereads,
            notes=payload.notes,
            read_date=payload.read_date,
        )
        saved = repository.get_user_book_by_id(user_id, record_id)
        if saved is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Saved reading record could not be reloaded.",
            )
        response.status_code = status.HTTP_201_CREATED
        return UserBookResponse.from_domain(saved)

    already_tracked = repository.get_user_book_by_isbn(user_id, canonical_isbn) is not None
    if not already_tracked:
        _enforce_cloud_book_quota(repository, user_id, cloud_config)

    existing_catalog_book = repository.get_book_by_isbn(canonical_isbn)
    cloud_override_fields: dict[str, object] = {}
    saved_as_private_manual = False
    if existing_catalog_book is not None:
        book_id = repository.save_book(existing_catalog_book)
    else:
        try:
            normalized_fetched = _fetch_verified_external_book(external_provider, canonical_isbn)
        except ProviderUnavailableError as exc:
            if payload.title and payload.title.strip():
                normalized_fetched = None
            else:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=(
                        f"External catalog lookup is temporarily unavailable ({exc}) "
                        "Please try again shortly or provide a 'title' to save it manually."
                    ),
                ) from exc
        if normalized_fetched is not None:
            if cloud_config.official_cloud_mode:
                # Never let user-supplied extras mutate the shared cloud catalog row;
                # route any missing fields the user supplied into per-user edition overrides.
                if normalized_fetched.literary_form is None and payload.literary_form is not None:
                    cloud_override_fields["literary_form"] = payload.literary_form
                if normalized_fetched.format is None and payload.format is not None:
                    cloud_override_fields["book_format"] = payload.format
                if normalized_fetched.page_count is None and payload.page_count is not None:
                    cloud_override_fields["page_count"] = payload.page_count
                if (
                    normalized_fetched.duration_minutes is None
                    and payload.duration_minutes is not None
                ):
                    cloud_override_fields["duration_minutes"] = payload.duration_minutes
                if normalized_fetched.cover_url is None and payload.cover_url is not None:
                    cloud_override_fields["cover_url"] = payload.cover_url
                book_id = repository.save_book(normalize_book(normalized_fetched))
            else:
                if normalized_fetched.literary_form is None and payload.literary_form is not None:
                    normalized_fetched.literary_form = payload.literary_form
                if normalized_fetched.format is None and payload.format is not None:
                    normalized_fetched.format = payload.format
                if normalized_fetched.page_count is None and payload.page_count is not None:
                    normalized_fetched.page_count = payload.page_count
                if (
                    normalized_fetched.duration_minutes is None
                    and payload.duration_minutes is not None
                ):
                    normalized_fetched.duration_minutes = payload.duration_minutes
                if normalized_fetched.cover_url is None and payload.cover_url is not None:
                    normalized_fetched.cover_url = payload.cover_url
                book_id = repository.save_book(normalize_book(normalized_fetched))
        elif payload.title and payload.title.strip():
            # In Official Cloud Mode, non-admin manual fallbacks stay scoped privately
            # to the creator (isbn=None, created_by_user_id=user_id) so unprivileged
            # users cannot squat on or poison global ISBN rows.
            current_user = (
                repository.get_user_by_id(user_id) if cloud_config.official_cloud_mode else None
            )
            isolate_manual_fallback = cloud_config.official_cloud_mode and (
                current_user is None or current_user.role != "admin"
            )
            saved_as_private_manual = isolate_manual_fallback
            manual_book = normalize_book(
                Book(
                    isbn=None if isolate_manual_fallback else canonical_isbn,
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
                    created_by_user_id=user_id if isolate_manual_fallback else None,
                ),
                preserve_explicit_broad=True,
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

    if already_tracked and not saved_as_private_manual:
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
        record_id = repository.save_user_book(
            user_id=user_id,
            book_id=book_id,
            status=payload.status,
            rating=payload.rating,
            rereads=payload.rereads,
            notes=payload.notes,
            read_date=payload.read_date,
        )
        if cloud_override_fields:
            saved = repository.patch_book_edition_by_record_id(
                user_id=user_id,
                record_id=record_id,
                isolate_user_override=True,
                **cloud_override_fields,  # type: ignore[arg-type]
            )
        else:
            saved = repository.get_user_book_by_id(user_id, record_id)
    if saved is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Saved reading record could not be reloaded.",
        )

    response.status_code = (
        status.HTTP_200_OK
        if (already_tracked and not saved_as_private_manual)
        else status.HTTP_201_CREATED
    )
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
    _admin_user: AdminUserDep,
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
