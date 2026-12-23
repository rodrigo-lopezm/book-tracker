from __future__ import annotations

from collections.abc import Sequence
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
    BookQuoteResponse,
    BookQuotesListResponse,
    BookResponse,
    CommunitySuggestionsResponse,
    CreateBookQuoteRequest,
    CreateReadingSessionRequest,
    CsvEnrichRequest,
    CsvEnrichResponse,
    CsvImportPreviewRequest,
    CsvImportPreviewResponse,
    CsvImportPreviewRow,
    CsvImportRequest,
    CsvImportResponse,
    CsvRowIssueResponse,
    JsonBackupIssueResponse,
    JsonBackupPreviewEntry,
    JsonBackupPreviewRequest,
    JsonBackupPreviewResponse,
    JsonBackupRestoreRequest,
    JsonBackupRestoreResponse,
    LinkEditionWorkRequest,
    PaginatedResponse,
    PatchBookEditionRequest,
    PatchUserBookRequest,
    ReadingProgressResponse,
    ReadingSessionCreateResponse,
    ReadingSessionResponse,
    ReadingSessionsListResponse,
    SetUserBookShelvesRequest,
    TrackBookRequest,
    UpdateUserBookRequest,
    UserBookResponse,
    WorkResponse,
)
from src.core.backup_restore import (
    ParsedBackupBookEntry,
    ParsedBackupQuote,
    ParsedBackupSession,
    match_existing_backup_entry,
    parse_backup_json,
    quote_dedup_key,
    session_dedup_key,
)
from src.core.consensus import compute_community_suggestions
from src.core.csv_migration import (
    ParsedCsvBookRow,
    build_existing_lookup,
    build_title_only_key,
    export_books_to_csv,
    match_existing_record,
    parse_books_csv,
)
from src.core.errors import ProviderUnavailableError, ShelfAlreadyExistsError
from src.core.interfaces import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    UNSET,
    BookProvider,
    BookRepository,
    SortDirection,
    UserBookSortField,
)
from src.core.models import Book, User, UserBook
from src.core.normalizers import normalize_book
from src.core.utils import to_isbn13, validate_isbn
from src.core.validators import (
    MAX_DB_ID,
    MAX_PAGE_OFFSET,
    MAX_SHELVES_PER_BOOK,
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
QuoteIdPath = Annotated[int, Path(ge=1, le=MAX_DB_ID)]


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
    shelf: Annotated[str | None, Query()] = None,
    lent: Annotated[bool | None, Query()] = None,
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
        shelf=shelf,
        lent=lent,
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


MAX_CSV_PREVIEW_SAMPLES = 25
MAX_CSV_IMPORT_WARNINGS = 50


def _get_cloud_quota_state(
    repository: BookRepository,
    user_id: str,
    cloud_config: CloudConfig,
) -> tuple[int | None, int | None]:
    if not cloud_config.official_cloud_mode:
        return None, None
    user = repository.get_user_by_id(user_id)
    max_books = cloud_config.max_books_for_user(user)
    if max_books is None:
        return None, None
    tracked_count = repository.count_user_books(user_id)
    return max_books, max(0, max_books - tracked_count)


def _needs_metadata_enrichment(book: Book) -> bool:
    if book.isbn is None or not validate_isbn(book.isbn):
        return False
    return not book.cover_url or not book.genres or book.page_count is None or not book.language


def _build_missing_edition_patch(
    existing_book: Book,
    *,
    book_format: str | None = None,
    language: str | None = None,
    page_count: int | None = None,
    duration_minutes: int | None = None,
    publisher: str | None = None,
    publish_date: str | None = None,
    cover_url: str | None = None,
    literary_form: str | None = None,
    genres: Sequence[str] | None = None,
) -> dict[str, object]:
    patch: dict[str, object] = {}
    if existing_book.format is None and book_format is not None:
        patch["book_format"] = book_format
    if not existing_book.language and language:
        patch["language"] = language
    if existing_book.page_count is None and page_count is not None:
        patch["page_count"] = page_count
    if existing_book.duration_minutes is None and duration_minutes is not None:
        patch["duration_minutes"] = duration_minutes
    if not existing_book.publisher and publisher:
        patch["publisher"] = publisher
    if not existing_book.publish_date and publish_date:
        patch["publish_date"] = publish_date
    if not existing_book.cover_url and cover_url:
        patch["cover_url"] = cover_url
    if existing_book.literary_form is None and literary_form is not None:
        patch["literary_form"] = literary_form
    clean_genres = [genre for genre in (genres or ()) if genre]
    if not existing_book.genres and clean_genres:
        patch["genres"] = clean_genres
    return patch


def _compute_non_destructive_user_book_patch(
    existing: UserBook,
    row: ParsedCsvBookRow | ParsedBackupBookEntry,
) -> dict[str, object]:
    patch: dict[str, object] = {}
    if (existing.status == "to_read" and row.status != "to_read") or (
        row.status == "completed" and existing.status != "completed"
    ):
        patch["status"] = row.status
    if existing.rating is None and row.rating is not None:
        patch["rating"] = row.rating
    if (existing.notes is None or not existing.notes.strip()) and row.notes:
        patch["notes"] = row.notes
    if (existing.read_date is None or not existing.read_date.strip()) and row.read_date:
        patch["read_date"] = row.read_date
    if row.rereads > existing.rereads:
        patch["rereads"] = row.rereads
    if isinstance(row, ParsedBackupBookEntry) and existing.lent_to is None and row.lent_to:
        patch["lent_to"] = row.lent_to
        if row.lent_date:
            patch["lent_date"] = row.lent_date
    return patch


@router.get("/export/csv")
def export_books_csv(
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> Response:
    records = repository.list_user_books(user_id)
    csv_content = export_books_to_csv(records)
    return Response(
        content=csv_content,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="leafline-library.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/import/csv/preview", response_model=CsvImportPreviewResponse)
def preview_csv_import(
    payload: CsvImportPreviewRequest,
    repository: RepositoryDep,
    user_id: UserIdDep,
    cloud_config: CloudConfigDep,
) -> CsvImportPreviewResponse:
    try:
        parsed = parse_books_csv(payload.csv_text)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    by_isbn, by_match_key = build_existing_lookup(repository.list_user_books(user_id))
    seen_isbns: set[str] = set()
    seen_all_match_keys: set[str] = set()
    seen_isbnless_match_keys: set[str] = set()
    seen_title_only_keys: set[str] = set()
    duplicate_count = 0
    missing_isbn_count = 0
    sample_rows: list[CsvImportPreviewRow] = []

    for row in parsed.rows:
        if row.isbn is None:
            missing_isbn_count += 1
        existing = match_existing_record(row, by_isbn, by_match_key)
        title_key = (
            build_title_only_key(row.title)
            if row.isbn is None and not row.match_key and not row.authors
            else ""
        )
        if row.isbn is not None:
            in_csv_duplicate = row.isbn in seen_isbns or (
                bool(row.match_key) and row.match_key in seen_isbnless_match_keys
            )
        elif row.match_key:
            in_csv_duplicate = row.match_key in seen_all_match_keys
        else:
            in_csv_duplicate = bool(title_key) and title_key in seen_title_only_keys
        is_duplicate = existing is not None or in_csv_duplicate
        if is_duplicate:
            duplicate_count += 1
        else:
            if row.isbn is not None:
                seen_isbns.add(row.isbn)
                if row.match_key:
                    seen_all_match_keys.add(row.match_key)
            elif row.match_key:
                seen_all_match_keys.add(row.match_key)
                seen_isbnless_match_keys.add(row.match_key)
            elif title_key:
                seen_title_only_keys.add(title_key)

        if len(sample_rows) < MAX_CSV_PREVIEW_SAMPLES:
            sample_rows.append(
                CsvImportPreviewRow(
                    row_number=row.row_number,
                    title=row.title,
                    authors=list(row.authors),
                    isbn=row.isbn,
                    status=row.status,
                    rating=row.rating,
                    read_date=row.read_date,
                    is_duplicate=is_duplicate,
                    warnings=list(row.warnings),
                )
            )

    invalid_rows = [
        CsvRowIssueResponse(
            row_number=issue.row_number,
            title=issue.title,
            reason=issue.reason,
        )
        for issue in parsed.invalid_rows[:MAX_CSV_PREVIEW_SAMPLES]
    ]
    cloud_max_books, cloud_remaining_slots = _get_cloud_quota_state(
        repository, user_id, cloud_config
    )

    return CsvImportPreviewResponse(
        detected_format=parsed.detected_format,
        total_rows=parsed.total_rows,
        ready_to_import=len(parsed.rows) - duplicate_count,
        duplicate_count=duplicate_count,
        invalid_count=len(parsed.invalid_rows),
        missing_isbn_count=missing_isbn_count,
        ignored_custom_shelves_count=parsed.ignored_custom_shelves_count,
        sample_rows=sample_rows,
        invalid_rows=invalid_rows,
        cloud_max_books=cloud_max_books,
        cloud_remaining_slots=cloud_remaining_slots,
    )


@router.post("/import/csv", response_model=CsvImportResponse)
def import_csv_books(
    payload: CsvImportRequest,
    repository: RepositoryDep,
    user_id: UserIdDep,
    cloud_config: CloudConfigDep,
) -> CsvImportResponse:
    try:
        parsed = parse_books_csv(payload.csv_text)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    by_isbn, by_match_key = build_existing_lookup(repository.list_user_books(user_id))
    current_user = repository.get_user_by_id(user_id) if cloud_config.official_cloud_mode else None
    _, remaining_slots = _get_cloud_quota_state(repository, user_id, cloud_config)
    isolate_new_isbn = cloud_config.official_cloud_mode and (
        current_user is None or current_user.role != "admin"
    )

    imported_count = 0
    updated_count = 0
    skipped_duplicates_count = 0
    skipped_quota_count = 0
    enrichable_record_ids: list[int] = []
    warnings: list[str] = []
    dropped_warnings = 0

    def _record_warning(message: str) -> None:
        nonlocal dropped_warnings
        if len(warnings) < MAX_CSV_IMPORT_WARNINGS:
            warnings.append(message)
        else:
            dropped_warnings += 1

    for row in parsed.rows:
        for row_warning in row.warnings:
            _record_warning(f"Row {row.row_number}: {row_warning}")

        existing = match_existing_record(row, by_isbn, by_match_key)
        if existing is not None:
            if not payload.update_existing:
                skipped_duplicates_count += 1
                continue
            patch_fields = _compute_non_destructive_user_book_patch(existing, row)
            if not patch_fields:
                skipped_duplicates_count += 1
                continue
            updated = repository.patch_user_book_by_id(
                user_id=user_id,
                record_id=existing.id,
                **patch_fields,  # type: ignore[arg-type]
            )
            if updated is not None:
                updated_count += 1
                for key, value in list(by_isbn.items()):
                    if value is existing:
                        by_isbn[key] = updated
                for key, value in list(by_match_key.items()):
                    if value is existing:
                        by_match_key[key] = updated
            else:
                skipped_duplicates_count += 1
            continue

        if remaining_slots is not None:
            if remaining_slots <= 0:
                skipped_quota_count += 1
                continue
            remaining_slots -= 1

        cached_book = repository.get_book_by_isbn(row.isbn) if row.isbn is not None else None
        edition_override_patch: dict[str, object] = {}
        if cached_book is not None:
            book_id = repository.save_book(cached_book)
            edition_override_patch = _build_missing_edition_patch(
                cached_book,
                book_format=row.book_format,
                language=row.language,
                page_count=row.page_count,
                duration_minutes=row.duration_minutes,
                publisher=row.publisher,
                publish_date=row.publish_date,
                cover_url=row.cover_url,
                literary_form=row.literary_form,
                genres=row.genres,
            )
        else:
            book_isbn = None if isolate_new_isbn else row.isbn
            created_by_user_id = user_id if book_isbn is None else None
            manual_book = normalize_book(
                Book(
                    isbn=book_isbn,
                    title=row.title,
                    authors=list(row.authors),
                    genres=list(row.genres) if row.genres is not None else None,
                    publish_date=row.publish_date,
                    literary_form=row.literary_form,
                    format=row.book_format,
                    page_count=row.page_count,
                    duration_minutes=row.duration_minutes,
                    language=row.language,
                    publisher=row.publisher,
                    cover_url=row.cover_url,
                    source="manual",
                    created_by_user_id=created_by_user_id,
                ),
                preserve_explicit_broad=True,
            )
            book_id = repository.save_book(manual_book)

        record_id = repository.save_user_book(
            user_id=user_id,
            book_id=book_id,
            status=row.status,
            rating=row.rating,
            rereads=row.rereads,
            notes=row.notes,
            read_date=row.read_date,
        )
        if edition_override_patch:
            saved = repository.patch_book_edition_by_record_id(
                user_id=user_id,
                record_id=record_id,
                isolate_user_override=True,
                **edition_override_patch,  # type: ignore[arg-type]
            )
        else:
            saved = repository.get_user_book_by_id(user_id, record_id)
        if saved is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Imported reading record could not be reloaded.",
            )

        imported_count += 1
        if saved.book.isbn:
            by_isbn.setdefault(saved.book.isbn, saved)
        if row.isbn:
            by_isbn.setdefault(row.isbn, saved)
        if row.match_key:
            if saved.book.isbn is None:
                by_match_key[row.match_key] = saved
            else:
                by_match_key.setdefault(row.match_key, saved)
        elif saved.book.isbn is None and not row.authors:
            title_key = build_title_only_key(row.title)
            if title_key:
                by_match_key.setdefault(title_key, saved)
        if _needs_metadata_enrichment(saved.book):
            enrichable_record_ids.append(record_id)

    if dropped_warnings > 0:
        warnings.append(f"...and {dropped_warnings} additional warning(s) omitted.")

    return CsvImportResponse(
        detected_format=parsed.detected_format,
        imported_count=imported_count,
        updated_count=updated_count,
        skipped_duplicates_count=skipped_duplicates_count,
        skipped_quota_count=skipped_quota_count,
        invalid_count=len(parsed.invalid_rows),
        enrichable_record_ids=enrichable_record_ids,
        warnings=warnings,
    )


@router.post("/import/csv/enrich", response_model=CsvEnrichResponse)
def enrich_csv_books(
    payload: CsvEnrichRequest,
    repository: RepositoryDep,
    external_provider: ProviderDep,
    user_id: UserIdDep,
    cloud_config: CloudConfigDep,
) -> CsvEnrichResponse:
    processed_count = 0
    enriched_count = 0
    not_found_count = 0
    provider_unavailable = False
    provider_error: str | None = None

    unique_record_ids = list(dict.fromkeys(payload.record_ids))
    for record_id in unique_record_ids:
        record = repository.get_user_book_by_id(user_id, record_id)
        if (
            record is None
            or record.book.isbn is None
            or not validate_isbn(record.book.isbn)
            or not _needs_metadata_enrichment(record.book)
        ):
            continue
        canonical_isbn = to_isbn13(record.book.isbn)
        try:
            fetched = _fetch_verified_external_book(external_provider, canonical_isbn)
        except ProviderUnavailableError as exc:
            provider_unavailable = True
            provider_error = str(exc)
            break
        except HTTPException:
            # Treat upstream mismatched-ISBN responses (502) as a miss for this item
            # so one dirty provider entry never aborts the rest of the batch.
            processed_count += 1
            not_found_count += 1
            continue
        processed_count += 1
        if fetched is None:
            not_found_count += 1
            continue
        edition_patch = _build_missing_edition_patch(
            record.book,
            book_format=fetched.format,
            language=fetched.language,
            page_count=fetched.page_count,
            duration_minutes=fetched.duration_minutes,
            publisher=fetched.publisher,
            publish_date=fetched.publish_date,
            cover_url=fetched.cover_url,
            literary_form=fetched.literary_form,
            genres=fetched.genres,
        )
        if edition_patch:
            repository.patch_book_edition_by_record_id(
                user_id=user_id,
                record_id=record_id,
                isolate_user_override=cloud_config.official_cloud_mode,
                **edition_patch,  # type: ignore[arg-type]
            )
            enriched_count += 1

    return CsvEnrichResponse(
        processed_count=processed_count,
        enriched_count=enriched_count,
        not_found_count=not_found_count,
        provider_unavailable=provider_unavailable,
        provider_error=provider_error,
    )


def _build_backup_override_patch(
    current_book: Book,
    entry: ParsedBackupBookEntry,
    *,
    force_all_non_null: bool = False,
) -> dict[str, object]:
    if not entry.has_user_override:
        return _build_missing_edition_patch(
            current_book,
            book_format=entry.book_format,
            language=entry.language,
            page_count=entry.page_count,
            duration_minutes=entry.duration_minutes,
            publisher=entry.publisher,
            publish_date=entry.publish_date,
            cover_url=entry.cover_url,
            literary_form=entry.literary_form,
            genres=entry.genres,
        )

    patch: dict[str, object] = {}
    if entry.book_format is not None and (
        force_all_non_null or entry.book_format != current_book.format
    ):
        patch["book_format"] = entry.book_format
    if entry.language and (force_all_non_null or entry.language != current_book.language):
        patch["language"] = entry.language
    if entry.page_count is not None and (
        force_all_non_null or entry.page_count != current_book.page_count
    ):
        patch["page_count"] = entry.page_count
    if entry.duration_minutes is not None and (
        force_all_non_null or entry.duration_minutes != current_book.duration_minutes
    ):
        patch["duration_minutes"] = entry.duration_minutes
    if entry.publisher and (force_all_non_null or entry.publisher != current_book.publisher):
        patch["publisher"] = entry.publisher
    if entry.publish_date and (
        force_all_non_null or entry.publish_date != current_book.publish_date
    ):
        patch["publish_date"] = entry.publish_date
    if entry.cover_url and (force_all_non_null or entry.cover_url != current_book.cover_url):
        patch["cover_url"] = entry.cover_url
    if entry.literary_form is not None and (
        force_all_non_null or entry.literary_form != current_book.literary_form
    ):
        patch["literary_form"] = entry.literary_form
    clean_genres = [genre for genre in (entry.genres or ()) if genre]
    if clean_genres and (force_all_non_null or clean_genres != list(current_book.genres or ())):
        patch["genres"] = clean_genres
    return patch


def _restore_sessions_for_record(
    repository: BookRepository,
    user_id: str,
    record_id: int,
    *,
    sessions: Sequence[ParsedBackupSession],
) -> tuple[int, int]:
    if not sessions:
        return 0, 0
    existing_result = repository.list_reading_sessions(user_id, record_id)
    existing_keys = (
        {session_dedup_key(session) for session in existing_result[0]}
        if existing_result is not None
        else set()
    )
    to_insert: list[dict[str, object]] = []
    skipped = 0
    for session in sessions:
        key = session_dedup_key(session)
        if key in existing_keys:
            skipped += 1
            continue
        existing_keys.add(key)
        to_insert.append(
            {
                "session_date": session.session_date,
                "pages_read": session.pages_read,
                "current_page": session.current_page,
                "duration_minutes": session.duration_minutes,
                "current_chapter": session.current_chapter,
                "notes": session.notes,
            }
        )
    if not to_insert:
        return 0, skipped
    restored = repository.add_reading_sessions_bulk(
        user_id,
        record_id,
        to_insert,
        promote_to_read=False,
    )
    return restored, skipped + (len(to_insert) - restored)


def _restore_quotes_for_record(
    repository: BookRepository,
    user_id: str,
    record_id: int,
    *,
    quotes: Sequence[ParsedBackupQuote],
) -> tuple[int, int]:
    if not quotes:
        return 0, 0
    existing_quotes = repository.list_book_quotes(user_id, record_id)
    existing_keys = (
        {quote_dedup_key(q) for q in existing_quotes} if existing_quotes is not None else set()
    )
    to_insert: list[dict[str, object]] = []
    skipped = 0
    for quote in quotes:
        key = quote_dedup_key(quote)
        if key in existing_keys:
            skipped += 1
            continue
        existing_keys.add(key)
        to_insert.append(
            {
                "quote_text": quote.quote_text,
                "page_number": quote.page_number,
                "chapter": quote.chapter,
                "note": quote.note,
            }
        )
    if not to_insert:
        return 0, skipped
    restored = repository.add_book_quotes_bulk(user_id, record_id, to_insert)
    return restored, skipped + (len(to_insert) - restored)


def _merge_shelves_for_record(
    repository: BookRepository,
    user_id: str,
    record: UserBook,
    *,
    entry_shelf_slugs: Sequence[str],
    shelf_id_by_slug: dict[str, int],
) -> UserBook:
    if not entry_shelf_slugs:
        return record
    existing_ids = [s.id for s in record.shelves]
    merged_ids = list(existing_ids)
    seen = set(existing_ids)
    for slug in entry_shelf_slugs:
        sid = shelf_id_by_slug.get(slug)
        if sid is not None and sid not in seen and len(merged_ids) < MAX_SHELVES_PER_BOOK:
            seen.add(sid)
            merged_ids.append(sid)
    if merged_ids == existing_ids:
        return record
    updated = repository.set_user_book_shelves(user_id, record.id, merged_ids)
    return updated if updated is not None else record


@router.post("/import/json/preview", response_model=JsonBackupPreviewResponse)
def preview_json_backup(
    payload: JsonBackupPreviewRequest,
    repository: RepositoryDep,
    user_id: UserIdDep,
    cloud_config: CloudConfigDep,
) -> JsonBackupPreviewResponse:
    try:
        parsed = parse_backup_json(payload.json_text)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    by_isbn, by_match_key = build_existing_lookup(repository.list_user_books(user_id))
    seen_isbns: set[str] = set()
    seen_all_match_keys: set[str] = set()
    seen_isbnless_match_keys: set[str] = set()
    seen_title_only_keys: set[str] = set()
    duplicate_count = 0
    ready_to_import = 0
    sample_entries: list[JsonBackupPreviewEntry] = []

    for entry in parsed.entries:
        title_key = (
            build_title_only_key(entry.title)
            if entry.isbn is None and not entry.match_key and not entry.authors
            else ""
        )
        if entry.isbn is not None:
            in_backup_duplicate = entry.isbn in seen_isbns or (
                bool(entry.match_key) and entry.match_key in seen_isbnless_match_keys
            )
        elif entry.match_key:
            in_backup_duplicate = entry.match_key in seen_all_match_keys
        else:
            in_backup_duplicate = bool(title_key) and title_key in seen_title_only_keys
        is_duplicate = (
            match_existing_backup_entry(entry, by_isbn, by_match_key) is not None
            or in_backup_duplicate
        )
        if is_duplicate:
            duplicate_count += 1
        else:
            ready_to_import += 1
            if entry.isbn is not None:
                seen_isbns.add(entry.isbn)
                if entry.match_key:
                    seen_all_match_keys.add(entry.match_key)
            elif entry.match_key:
                seen_all_match_keys.add(entry.match_key)
                seen_isbnless_match_keys.add(entry.match_key)
            elif title_key:
                seen_title_only_keys.add(title_key)

        if len(sample_entries) < MAX_CSV_PREVIEW_SAMPLES:
            sample_entries.append(
                JsonBackupPreviewEntry(
                    entry_index=entry.entry_index,
                    title=entry.title,
                    authors=list(entry.authors),
                    isbn=entry.isbn,
                    status=entry.status,
                    rating=entry.rating,
                    read_date=entry.read_date,
                    session_count=len(entry.sessions),
                    has_user_override=entry.has_user_override,
                    is_duplicate=is_duplicate,
                    warnings=list(entry.warnings),
                )
            )

    existing_goals_count = 0
    if parsed.goals:
        existing_goal_years = {goal.year for goal in repository.list_reading_goals(user_id)}
        existing_goals_count = sum(1 for goal in parsed.goals if goal.year in existing_goal_years)

    cloud_max_books, cloud_remaining_slots = _get_cloud_quota_state(
        repository, user_id, cloud_config
    )
    return JsonBackupPreviewResponse(
        schema_version=parsed.schema_version,
        exported_at=parsed.exported_at,
        total_books=parsed.total_books,
        ready_to_import=ready_to_import,
        duplicate_count=duplicate_count,
        invalid_count=len(parsed.invalid_entries),
        total_sessions=parsed.total_sessions,
        overrides_count=parsed.overrides_count,
        total_goals=parsed.total_goals,
        existing_goals_count=existing_goals_count,
        total_shelves=parsed.total_shelves,
        total_quotes=parsed.total_quotes,
        sample_entries=sample_entries,
        invalid_entries=[
            JsonBackupIssueResponse(
                entry_index=issue.entry_index,
                title=issue.title,
                reason=issue.reason,
            )
            for issue in parsed.invalid_entries[:MAX_CSV_PREVIEW_SAMPLES]
        ],
        cloud_max_books=cloud_max_books,
        cloud_remaining_slots=cloud_remaining_slots,
    )


@router.post("/import/json", response_model=JsonBackupRestoreResponse)
def restore_json_backup(
    payload: JsonBackupRestoreRequest,
    repository: RepositoryDep,
    user_id: UserIdDep,
    cloud_config: CloudConfigDep,
) -> JsonBackupRestoreResponse:
    try:
        parsed = parse_backup_json(payload.json_text)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    by_isbn, by_match_key = build_existing_lookup(repository.list_user_books(user_id))
    _, remaining_slots = _get_cloud_quota_state(repository, user_id, cloud_config)
    current_user = repository.get_user_by_id(user_id) if cloud_config.official_cloud_mode else None
    isolate_new_isbn = cloud_config.official_cloud_mode and (
        current_user is None or current_user.role != "admin"
    )

    imported_books_count = 0
    updated_books_count = 0
    skipped_duplicates_count = 0
    skipped_quota_count = 0
    sessions_restored_count = 0
    sessions_skipped_count = 0
    overrides_restored_count = 0
    goals_restored_count = 0
    goals_skipped_count = 0
    shelves_restored_count = 0
    quotes_restored_count = 0
    quotes_skipped_count = 0
    warnings: list[str] = []
    dropped_warnings = 0

    def _record_warning(message: str) -> None:
        nonlocal dropped_warnings
        if len(warnings) < MAX_CSV_IMPORT_WARNINGS:
            warnings.append(message)
        else:
            dropped_warnings += 1

    for shelf_warning in parsed.shelf_warnings:
        _record_warning(shelf_warning)

    shelf_id_by_slug: dict[str, int] = {}
    if parsed.shelves:
        existing_shelves = repository.list_shelves(user_id)
        shelf_id_by_slug = {shelf.slug: shelf.id for shelf in existing_shelves}
        for backup_shelf in parsed.shelves:
            if backup_shelf.slug in shelf_id_by_slug:
                continue
            try:
                created_shelf = repository.create_shelf(
                    user_id,
                    name=backup_shelf.name,
                    color=backup_shelf.color,
                )
                shelf_id_by_slug[created_shelf.slug] = created_shelf.id
                shelves_restored_count += 1
            except (ShelfAlreadyExistsError, ValueError) as exc:
                _record_warning(f"Shelf {backup_shelf.name!r}: {exc}")

    for entry in parsed.entries:
        for entry_warning in entry.warnings:
            _record_warning(f"Book #{entry.entry_index}: {entry_warning}")

        existing = match_existing_backup_entry(entry, by_isbn, by_match_key)
        if existing is not None:
            if payload.update_existing:
                patch_fields = _compute_non_destructive_user_book_patch(existing, entry)
                book_updated = False
                if patch_fields:
                    updated = repository.patch_user_book_by_id(
                        user_id=user_id,
                        record_id=existing.id,
                        **patch_fields,  # type: ignore[arg-type]
                    )
                    if updated is not None:
                        book_updated = True
                        for key, value in list(by_isbn.items()):
                            if value is existing:
                                by_isbn[key] = updated
                        for key, value in list(by_match_key.items()):
                            if value is existing:
                                by_match_key[key] = updated
                        existing = updated
                if entry.has_user_override:
                    override_patch = _build_backup_override_patch(existing.book, entry)
                    if override_patch:
                        overridden = repository.patch_book_edition_by_record_id(
                            user_id=user_id,
                            record_id=existing.id,
                            isolate_user_override=True,
                            **override_patch,  # type: ignore[arg-type]
                        )
                        if overridden is not None:
                            book_updated = True
                            if overridden.has_user_override:
                                overrides_restored_count += 1
                            for key, value in list(by_isbn.items()):
                                if value is existing:
                                    by_isbn[key] = overridden
                            for key, value in list(by_match_key.items()):
                                if value is existing:
                                    by_match_key[key] = overridden
                            existing = overridden
                if book_updated:
                    updated_books_count += 1
                else:
                    skipped_duplicates_count += 1
            else:
                skipped_duplicates_count += 1

            restored, skipped = _restore_sessions_for_record(
                repository,
                user_id,
                existing.id,
                sessions=entry.sessions,
            )
            sessions_restored_count += restored
            sessions_skipped_count += skipped

            q_restored, q_skipped = _restore_quotes_for_record(
                repository,
                user_id,
                existing.id,
                quotes=entry.quotes,
            )
            quotes_restored_count += q_restored
            quotes_skipped_count += q_skipped

            if entry.shelf_slugs:
                _merge_shelves_for_record(
                    repository,
                    user_id,
                    existing,
                    entry_shelf_slugs=entry.shelf_slugs,
                    shelf_id_by_slug=shelf_id_by_slug,
                )
            continue

        if remaining_slots is not None:
            if remaining_slots <= 0:
                skipped_quota_count += 1
                continue
            remaining_slots -= 1

        cached_book = repository.get_book_by_isbn(entry.isbn) if entry.isbn is not None else None
        edition_patch: dict[str, object] = {}
        isolate_override = False
        if cached_book is not None:
            book_id = repository.save_book(cached_book)
            isolate_override = True
            edition_patch = _build_backup_override_patch(
                cached_book,
                entry,
                force_all_non_null=entry.has_user_override,
            )
        else:
            book_isbn = None if isolate_new_isbn else entry.isbn
            created_by = user_id if (isolate_new_isbn or book_isbn is None) else None
            normalized_book = normalize_book(
                Book(
                    isbn=book_isbn,
                    title=entry.title,
                    authors=list(entry.authors),
                    genres=list(entry.genres) if entry.genres is not None else None,
                    publish_date=entry.publish_date,
                    work_id=entry.work_id,
                    cover_url=entry.cover_url,
                    literary_form=entry.literary_form,
                    format=entry.book_format,
                    page_count=entry.page_count,
                    duration_minutes=entry.duration_minutes,
                    language=entry.language,
                    publisher=entry.publisher,
                    source=entry.source if not isolate_new_isbn else "manual",
                    created_by_user_id=created_by,
                ),
                preserve_explicit_broad=True,
            )
            book_id = repository.save_book(normalized_book)

        record_id = repository.save_user_book(
            user_id=user_id,
            book_id=book_id,
            status=entry.status,
            rating=entry.rating,
            rereads=entry.rereads,
            notes=entry.notes,
            read_date=entry.read_date,
            lent_to=entry.lent_to,
            lent_date=entry.lent_date,
        )
        saved: UserBook | None = None
        if edition_patch:
            saved = repository.patch_book_edition_by_record_id(
                user_id=user_id,
                record_id=record_id,
                isolate_user_override=isolate_override,
                **edition_patch,  # type: ignore[arg-type]
            )
            if saved is not None and saved.has_user_override:
                overrides_restored_count += 1

        restored, skipped = _restore_sessions_for_record(
            repository,
            user_id,
            record_id,
            sessions=entry.sessions,
        )
        sessions_restored_count += restored
        sessions_skipped_count += skipped

        q_restored, q_skipped = _restore_quotes_for_record(
            repository,
            user_id,
            record_id,
            quotes=entry.quotes,
        )
        quotes_restored_count += q_restored
        quotes_skipped_count += q_skipped

        if saved is None:
            saved = repository.get_user_book_by_id(user_id, record_id)
        if saved is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Restored reading record could not be reloaded.",
            )
        if entry.shelf_slugs:
            saved = _merge_shelves_for_record(
                repository,
                user_id,
                saved,
                entry_shelf_slugs=entry.shelf_slugs,
                shelf_id_by_slug=shelf_id_by_slug,
            )

        imported_books_count += 1
        if saved.book.isbn:
            by_isbn.setdefault(saved.book.isbn, saved)
        if entry.isbn:
            by_isbn.setdefault(entry.isbn, saved)
        if entry.match_key:
            if saved.book.isbn is None:
                by_match_key[entry.match_key] = saved
            else:
                by_match_key.setdefault(entry.match_key, saved)
        elif saved.book.isbn is None and not entry.authors:
            title_key = build_title_only_key(entry.title)
            if title_key:
                by_match_key.setdefault(title_key, saved)

    for goal_warning in parsed.goal_warnings:
        _record_warning(goal_warning)

    if parsed.goals:
        existing_goals = {goal.year: goal for goal in repository.list_reading_goals(user_id)}
        for goal_entry in parsed.goals:
            existing_goal = existing_goals.get(goal_entry.year)
            if existing_goal is None:
                repository.upsert_reading_goal(
                    user_id,
                    goal_entry.year,
                    target_books=goal_entry.target_books,
                    target_pages=goal_entry.target_pages,
                    target_listening_minutes=goal_entry.target_listening_minutes,
                )
                goals_restored_count += 1
            elif payload.update_existing and (
                existing_goal.target_books != goal_entry.target_books
                or existing_goal.target_pages != goal_entry.target_pages
                or existing_goal.target_listening_minutes != goal_entry.target_listening_minutes
            ):
                repository.upsert_reading_goal(
                    user_id,
                    goal_entry.year,
                    target_books=goal_entry.target_books,
                    target_pages=goal_entry.target_pages,
                    target_listening_minutes=goal_entry.target_listening_minutes,
                )
                goals_restored_count += 1
            else:
                goals_skipped_count += 1

    if dropped_warnings > 0:
        warnings.append(f"...and {dropped_warnings} additional warning(s) omitted.")

    return JsonBackupRestoreResponse(
        schema_version=parsed.schema_version,
        imported_books_count=imported_books_count,
        updated_books_count=updated_books_count,
        skipped_duplicates_count=skipped_duplicates_count,
        skipped_quota_count=skipped_quota_count,
        invalid_count=len(parsed.invalid_entries),
        sessions_restored_count=sessions_restored_count,
        sessions_skipped_count=sessions_skipped_count,
        overrides_restored_count=overrides_restored_count,
        goals_restored_count=goals_restored_count,
        goals_skipped_count=goals_skipped_count,
        shelves_restored_count=shelves_restored_count,
        quotes_restored_count=quotes_restored_count,
        quotes_skipped_count=quotes_skipped_count,
        warnings=warnings,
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
        lent_to=payload.lent_to,
        lent_date=payload.lent_date,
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
        lent_to=payload.lent_to if "lent_to" in fields else UNSET,
        lent_date=payload.lent_date if "lent_date" in fields else UNSET,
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


@router.put("/records/{record_id}/shelves", response_model=UserBookResponse)
def set_book_record_shelves(
    record_id: RecordIdPath,
    payload: SetUserBookShelvesRequest,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> UserBookResponse:
    try:
        updated = repository.set_user_book_shelves(user_id, record_id, payload.shelf_ids)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tracked book record {record_id} not found.",
        )
    return UserBookResponse.from_domain(updated)


@router.get("/records/{record_id}/quotes", response_model=BookQuotesListResponse)
def list_book_record_quotes(
    record_id: RecordIdPath,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> BookQuotesListResponse:
    quotes = repository.list_book_quotes(user_id, record_id)
    if quotes is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tracked book record {record_id} not found.",
        )
    return BookQuotesListResponse(items=[BookQuoteResponse.from_domain(q) for q in quotes])


@router.post(
    "/records/{record_id}/quotes",
    response_model=BookQuoteResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_book_record_quote(
    record_id: RecordIdPath,
    payload: CreateBookQuoteRequest,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> BookQuoteResponse:
    created = repository.add_book_quote(
        user_id,
        record_id,
        quote_text=payload.quote_text,
        page_number=payload.page_number,
        chapter=payload.chapter,
        note=payload.note,
    )
    if created is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Tracked book record {record_id} not found.",
        )
    return BookQuoteResponse.from_domain(created)


@router.delete(
    "/records/{record_id}/quotes/{quote_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_book_record_quote(
    record_id: RecordIdPath,
    quote_id: QuoteIdPath,
    repository: RepositoryDep,
    user_id: UserIdDep,
) -> Response:
    deleted = repository.delete_book_quote(user_id, record_id, quote_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Quote {quote_id} not found for record {record_id}.",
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
            lent_to=payload.lent_to,
            lent_date=payload.lent_date,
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
            lent_to=payload.lent_to if "lent_to" in fields else UNSET,
            lent_date=payload.lent_date if "lent_date" in fields else UNSET,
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
            lent_to=payload.lent_to,
            lent_date=payload.lent_date,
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
        lent_to=payload.lent_to,
        lent_date=payload.lent_date,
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
        lent_to=payload.lent_to if "lent_to" in fields else UNSET,
        lent_date=payload.lent_date if "lent_date" in fields else UNSET,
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
