from __future__ import annotations

from typing import Generic, Literal, TypeVar
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.core.analytics import (
    ActiveBookProgress,
    AnalyticsAdvanced,
    AnalyticsKpis,
    AnalyticsOverview,
    AnnualGoalProgress,
    FormatStat,
    GenreRatingInsight,
    GoalMetricName,
    GoalMetricProgress,
    GoalPaceStatus,
    LanguageStat,
    LiteraryFormStat,
    MonthlyPacePoint,
    RankedEntityStat,
    RatingBucket,
    ReadingStreakStats,
    RereadHighlight,
    SessionPacePoint,
    StatusCount,
    YearlyPacePoint,
)
from src.core.backup_restore import MAX_BACKUP_JSON_BYTES
from src.core.consensus import (
    CommunityFieldSuggestion,
    CommunitySuggestions,
    ConsensusField,
)
from src.core.csv_migration import MAX_CSV_BYTES, MAX_ENRICH_BATCH, CsvSourceFormat
from src.core.models import (
    Book,
    BookFormat,
    BookQuote,
    CatalogSource,
    EditionOverride,
    LiteraryForm,
    OAuthAccount,
    OAuthProvider,
    ReadingGoal,
    ReadingProgress,
    ReadingSession,
    ReadingStatus,
    Shelf,
    ShelfColor,
    User,
    UserBook,
    UserBookExportEntry,
    UserDataExport,
    UserRole,
    UserTier,
    Work,
    WorkRanking,
)
from src.core.validators import (
    MAX_DB_ID,
    MAX_SHELVES_PER_BOOK,
    normalize_display_name,
    normalize_email,
    normalize_username,
    validate_book_format,
    validate_current_page,
    validate_duration_minutes,
    validate_lent_date,
    validate_lent_to,
    validate_literary_form,
    validate_optional_isbn,
    validate_page_count,
    validate_pages_read,
    validate_password,
    validate_quote_chapter,
    validate_quote_note,
    validate_quote_page_number,
    validate_quote_text,
    validate_rating,
    validate_read_date,
    validate_reading_session_fields,
    validate_reading_status,
    validate_rereads,
    validate_session_chapter,
    validate_session_date,
    validate_session_notes,
    validate_shelf_color,
    validate_shelf_name,
    validate_target_books,
    validate_target_listening_minutes,
    validate_target_pages,
)

T = TypeVar("T")

MAX_NOTES_LENGTH = 10_000
MAX_TITLE_LENGTH = 500
MAX_PUBLISHER_LENGTH = 300
MAX_LANGUAGE_LENGTH = 64
MAX_LITERARY_FORM_LENGTH = 100
MAX_PUBLISH_DATE_LENGTH = 100
MAX_COVER_URL_LENGTH = 2048
MAX_LIST_ITEMS = 50
MAX_LIST_ITEM_LENGTH = 200


def _validate_positive_work_id(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_DB_ID:
        raise ValueError(f"Work ID must be an integer between 1 and {MAX_DB_ID}.")
    return value


def _validate_notes(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Notes must be a string or None.")
    cleaned = value.strip()
    if len(cleaned) > MAX_NOTES_LENGTH:
        raise ValueError(f"Notes must be at most {MAX_NOTES_LENGTH} characters.")
    return cleaned or None


def _validate_cover_url(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("cover_url must be a string or None.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_COVER_URL_LENGTH:
        raise ValueError(f"cover_url must be at most {MAX_COVER_URL_LENGTH} characters.")
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc or not parsed.hostname:
        raise ValueError("cover_url must be a valid http:// or https:// URL.")
    return cleaned


def _validate_bounded_str_list(value: object, *, field_name: str) -> list[str] | None:
    if value is None:
        return None
    if not isinstance(value, list):
        raise ValueError(f"{field_name} must be a list of strings.")
    if len(value) > MAX_LIST_ITEMS:
        raise ValueError(f"{field_name} must contain at most {MAX_LIST_ITEMS} items.")
    result: list[str] = []
    for item in value:
        if not isinstance(item, str):
            raise ValueError(f"{field_name} items must be strings.")
        if len(item) > MAX_LIST_ITEM_LENGTH:
            raise ValueError(
                f"{field_name} items must be at most {MAX_LIST_ITEM_LENGTH} characters."
            )
        result.append(item)
    return result


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class BookResponse(BaseModel):
    isbn: str | None = None
    title: str
    authors: list[str]
    genres: list[str] | None = None
    publish_date: str | None = None
    work_id: str | None = None
    cover_url: str | None = None
    literary_form: LiteraryForm | None = None
    format: BookFormat | None = None
    page_count: int | None = None
    duration_minutes: int | None = None
    language: str | None = None
    publisher: str | None = None
    source: CatalogSource = "manual"
    created_by_user_id: str | None = None

    @classmethod
    def from_domain(cls, book: Book) -> BookResponse:
        return cls(
            isbn=book.isbn,
            title=book.title,
            authors=[author for author in book.authors if isinstance(author, str) and author],
            genres=book.genres,
            publish_date=book.publish_date,
            work_id=book.work_id,
            cover_url=book.cover_url,
            literary_form=book.literary_form,
            format=book.format,
            page_count=book.page_count,
            duration_minutes=book.duration_minutes,
            language=book.language,
            publisher=book.publisher,
            source=book.source,
            created_by_user_id=book.created_by_user_id,
        )


class ReadingProgressResponse(BaseModel):
    session_count: int = 0
    latest_page: int | None = None
    latest_chapter: str | None = None
    total_pages_logged: int = 0
    total_minutes_logged: int = 0
    last_session_date: str | None = None
    progress_percent: float | None = None

    @classmethod
    def from_domain(cls, progress: ReadingProgress) -> ReadingProgressResponse:
        return cls(
            session_count=progress.session_count,
            latest_page=progress.latest_page,
            latest_chapter=progress.latest_chapter,
            total_pages_logged=progress.total_pages_logged,
            total_minutes_logged=progress.total_minutes_logged,
            last_session_date=progress.last_session_date,
            progress_percent=progress.progress_percent,
        )


class ReadingSessionResponse(BaseModel):
    id: int
    user_book_id: int
    session_date: str
    pages_read: int | None = None
    current_page: int | None = None
    duration_minutes: int | None = None
    current_chapter: str | None = None
    notes: str | None = None
    created_at: str | None = None

    @classmethod
    def from_domain(cls, session: ReadingSession) -> ReadingSessionResponse:
        return cls(
            id=session.id,
            user_book_id=session.user_book_id,
            session_date=session.session_date,
            pages_read=session.pages_read,
            current_page=session.current_page,
            duration_minutes=session.duration_minutes,
            current_chapter=session.current_chapter,
            notes=session.notes,
            created_at=session.created_at,
        )


class ShelfResponse(BaseModel):
    id: int
    name: str
    slug: str
    color: ShelfColor | None = None
    book_count: int = 0
    created_at: str | None = None

    @classmethod
    def from_domain(cls, shelf: Shelf) -> ShelfResponse:
        return cls(
            id=shelf.id,
            name=shelf.name,
            slug=shelf.slug,
            color=shelf.color,
            book_count=shelf.book_count,
            created_at=shelf.created_at,
        )


class ShelvesListResponse(BaseModel):
    items: list[ShelfResponse] = Field(default_factory=list)


class CreateShelfRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    color: ShelfColor | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _check_name(cls, value: object) -> str:
        return validate_shelf_name(value)  # type: ignore[arg-type]

    @field_validator("color", mode="before")
    @classmethod
    def _check_color(cls, value: object) -> ShelfColor | None:
        return validate_shelf_color(value)  # type: ignore[arg-type]


class PatchShelfRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    color: ShelfColor | None = None

    @field_validator("name", mode="before")
    @classmethod
    def _check_name(cls, value: object) -> str:
        if value is None:
            raise ValueError("Shelf name cannot be null.")
        return validate_shelf_name(value)  # type: ignore[arg-type]

    @field_validator("color", mode="before")
    @classmethod
    def _check_color(cls, value: object) -> ShelfColor | None:
        return validate_shelf_color(value)  # type: ignore[arg-type]


class SetUserBookShelvesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    shelf_ids: list[int] = Field(default_factory=list)

    @field_validator("shelf_ids", mode="before")
    @classmethod
    def _check_shelf_ids(cls, value: object) -> list[int]:
        if not isinstance(value, list):
            raise ValueError("shelf_ids must be a list of positive integers.")
        if len(value) > MAX_SHELVES_PER_BOOK:
            raise ValueError(f"A book can belong to at most {MAX_SHELVES_PER_BOOK} shelves.")
        result: list[int] = []
        for item in value:
            if isinstance(item, bool) or not isinstance(item, int) or not 1 <= item <= MAX_DB_ID:
                raise ValueError(f"Shelf IDs must be integers between 1 and {MAX_DB_ID}.")
            result.append(item)
        return result


class BookQuoteResponse(BaseModel):
    id: int
    user_book_id: int
    quote_text: str
    page_number: int | None = None
    chapter: str | None = None
    note: str | None = None
    created_at: str | None = None

    @classmethod
    def from_domain(cls, quote: BookQuote) -> BookQuoteResponse:
        return cls(
            id=quote.id,
            user_book_id=quote.user_book_id,
            quote_text=quote.quote_text,
            page_number=quote.page_number,
            chapter=quote.chapter,
            note=quote.note,
            created_at=quote.created_at,
        )


class BookQuotesListResponse(BaseModel):
    items: list[BookQuoteResponse] = Field(default_factory=list)


class CreateBookQuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quote_text: str
    page_number: int | None = None
    chapter: str | None = None
    note: str | None = None

    @field_validator("quote_text", mode="before")
    @classmethod
    def _check_quote_text(cls, value: object) -> str:
        return validate_quote_text(value)  # type: ignore[arg-type]

    @field_validator("page_number", mode="before")
    @classmethod
    def _check_page_number(cls, value: object) -> int | None:
        return validate_quote_page_number(value)  # type: ignore[arg-type]

    @field_validator("chapter", mode="before")
    @classmethod
    def _check_chapter(cls, value: object) -> str | None:
        return validate_quote_chapter(value)  # type: ignore[arg-type]

    @field_validator("note", mode="before")
    @classmethod
    def _check_note(cls, value: object) -> str | None:
        return validate_quote_note(value)  # type: ignore[arg-type]


class UserBookResponse(BaseModel):
    id: int
    user_id: str
    book: BookResponse
    status: ReadingStatus
    rating: int | None = None
    rereads: int = 0
    notes: str | None = None
    read_date: str | None = None
    lent_to: str | None = None
    lent_date: str | None = None
    shelves: list[ShelfResponse] = Field(default_factory=list)
    progress: ReadingProgressResponse | None = None
    has_user_override: bool = False

    @classmethod
    def from_domain(cls, user_book: UserBook) -> UserBookResponse:
        return cls(
            id=user_book.id,
            user_id=user_book.user_id,
            book=BookResponse.from_domain(user_book.book),
            status=user_book.status,
            rating=user_book.rating,
            rereads=user_book.rereads,
            notes=user_book.notes,
            read_date=user_book.read_date,
            lent_to=user_book.lent_to,
            lent_date=user_book.lent_date,
            shelves=[ShelfResponse.from_domain(s) for s in user_book.shelves],
            progress=(
                ReadingProgressResponse.from_domain(user_book.progress)
                if user_book.progress is not None
                else None
            ),
            has_user_override=user_book.has_user_override,
        )


class CommunityFieldSuggestionResponse(BaseModel):
    field: ConsensusField
    suggested_value: str | int | list[str]
    support_count: int
    total_votes: int

    @classmethod
    def from_domain(cls, suggestion: CommunityFieldSuggestion) -> CommunityFieldSuggestionResponse:
        value: str | int | list[str] = (
            list(suggestion.suggested_value)
            if isinstance(suggestion.suggested_value, tuple)
            else suggestion.suggested_value
        )
        return cls(
            field=suggestion.field,
            suggested_value=value,
            support_count=suggestion.support_count,
            total_votes=suggestion.total_votes,
        )


class CommunitySuggestionsResponse(BaseModel):
    record_id: int
    quorum: int
    suggestions: list[CommunityFieldSuggestionResponse] = Field(default_factory=list)

    @classmethod
    def from_domain(
        cls,
        *,
        record_id: int,
        result: CommunitySuggestions,
    ) -> CommunitySuggestionsResponse:
        return cls(
            record_id=record_id,
            quorum=result.quorum,
            suggestions=[
                CommunityFieldSuggestionResponse.from_domain(item) for item in result.suggestions
            ],
        )


class ReadingSessionsListResponse(BaseModel):
    items: list[ReadingSessionResponse] = Field(default_factory=list)
    progress: ReadingProgressResponse


class ReadingSessionCreateResponse(BaseModel):
    session: ReadingSessionResponse
    record: UserBookResponse


class CreateReadingSessionRequest(BaseModel):
    """Payload to log a single reading session for a tracked book."""

    model_config = ConfigDict(extra="forbid")

    session_date: str
    pages_read: int | None = None
    current_page: int | None = None
    duration_minutes: int | None = None
    current_chapter: str | None = None
    notes: str | None = None

    @field_validator("session_date", mode="before")
    @classmethod
    def _check_session_date(cls, value: object) -> str:
        return validate_session_date(value)  # type: ignore[arg-type]

    @field_validator("pages_read", mode="before")
    @classmethod
    def _check_pages_read(cls, value: object) -> int | None:
        return validate_pages_read(value)  # type: ignore[arg-type]

    @field_validator("current_page", mode="before")
    @classmethod
    def _check_current_page(cls, value: object) -> int | None:
        return validate_current_page(value)  # type: ignore[arg-type]

    @field_validator("duration_minutes", mode="before")
    @classmethod
    def _check_duration_minutes(cls, value: object) -> int | None:
        return validate_duration_minutes(value)  # type: ignore[arg-type]

    @field_validator("current_chapter", mode="before")
    @classmethod
    def _check_current_chapter(cls, value: object) -> str | None:
        return validate_session_chapter(value)  # type: ignore[arg-type]

    @field_validator("notes", mode="before")
    @classmethod
    def _check_notes(cls, value: object) -> str | None:
        return validate_session_notes(value)  # type: ignore[arg-type]

    @model_validator(mode="after")
    def _check_non_empty_session(self) -> CreateReadingSessionRequest:
        validate_reading_session_fields(
            session_date=self.session_date,
            pages_read=self.pages_read,
            current_page=self.current_page,
            duration_minutes=self.duration_minutes,
            current_chapter=self.current_chapter,
            notes=self.notes,
        )
        return self


class BookLookupResponse(BaseModel):
    book: BookResponse
    in_local_catalog: bool
    already_tracked: bool
    existing_record: UserBookResponse | None = None


class WorkResponse(BaseModel):
    id: int
    canonical_title: str
    authors: list[str]
    genres: list[str]
    first_publish_date: str | None = None
    external_key: str | None = None
    match_key: str = ""
    literary_form: LiteraryForm | None = None

    @classmethod
    def from_domain(cls, work: Work) -> WorkResponse:
        return cls(
            id=work.id,
            canonical_title=work.canonical_title,
            authors=work.authors,
            genres=work.genres,
            first_publish_date=work.first_publish_date,
            external_key=work.external_key,
            match_key=work.match_key,
            literary_form=work.literary_form,
        )


class WorkRankingResponse(BaseModel):
    work: WorkResponse
    edition_count: int
    tracked_editions: int
    best_rating: int | None = None
    average_rating: float | None = None
    total_rereads: int = 0
    isbns: list[str] = Field(default_factory=list)

    @classmethod
    def from_domain(cls, ranking: WorkRanking) -> WorkRankingResponse:
        return cls(
            work=WorkResponse.from_domain(ranking.work),
            edition_count=ranking.edition_count,
            tracked_editions=ranking.tracked_editions,
            best_rating=ranking.best_rating,
            average_rating=ranking.average_rating,
            total_rereads=ranking.total_rereads,
            isbns=ranking.isbns,
        )


class UpdateUserBookRequest(BaseModel):
    status: ReadingStatus = "to_read"
    rating: int | None = None
    rereads: int = 0
    notes: str | None = None
    read_date: str | None = None
    lent_to: str | None = None
    lent_date: str | None = None

    @field_validator("status", mode="before")
    @classmethod
    def _check_status(cls, value: object) -> ReadingStatus:
        return validate_reading_status(value)  # type: ignore[arg-type]

    @field_validator("rating", mode="before")
    @classmethod
    def _check_rating(cls, value: object) -> int | None:
        return validate_rating(value)  # type: ignore[arg-type]

    @field_validator("rereads", mode="before")
    @classmethod
    def _check_rereads(cls, value: object) -> int:
        return validate_rereads(value)  # type: ignore[arg-type]

    @field_validator("notes", mode="before")
    @classmethod
    def _check_notes(cls, value: object) -> str | None:
        return _validate_notes(value)

    @field_validator("read_date", mode="before")
    @classmethod
    def _check_read_date(cls, value: object) -> str | None:
        return validate_read_date(value)  # type: ignore[arg-type]

    @field_validator("lent_to", mode="before")
    @classmethod
    def _check_lent_to(cls, value: object) -> str | None:
        return validate_lent_to(value)  # type: ignore[arg-type]

    @field_validator("lent_date", mode="before")
    @classmethod
    def _check_lent_date(cls, value: object) -> str | None:
        return validate_lent_date(value)  # type: ignore[arg-type]


class PatchUserBookRequest(BaseModel):
    status: ReadingStatus | None = None
    rating: int | None = None
    rereads: int | None = None
    notes: str | None = None
    read_date: str | None = None
    lent_to: str | None = None
    lent_date: str | None = None

    @field_validator("status", mode="before")
    @classmethod
    def _check_status(cls, value: object) -> ReadingStatus:
        if value is None:
            raise ValueError("status cannot be null.")
        return validate_reading_status(value)  # type: ignore[arg-type]

    @field_validator("rating", mode="before")
    @classmethod
    def _check_rating(cls, value: object) -> int | None:
        return validate_rating(value)  # type: ignore[arg-type]

    @field_validator("rereads", mode="before")
    @classmethod
    def _check_rereads(cls, value: object) -> int:
        if value is None:
            raise ValueError("rereads cannot be null.")
        return validate_rereads(value)  # type: ignore[arg-type]

    @field_validator("notes", mode="before")
    @classmethod
    def _check_notes(cls, value: object) -> str | None:
        return _validate_notes(value)

    @field_validator("read_date", mode="before")
    @classmethod
    def _check_read_date(cls, value: object) -> str | None:
        return validate_read_date(value)  # type: ignore[arg-type]

    @field_validator("lent_to", mode="before")
    @classmethod
    def _check_lent_to(cls, value: object) -> str | None:
        return validate_lent_to(value)  # type: ignore[arg-type]

    @field_validator("lent_date", mode="before")
    @classmethod
    def _check_lent_date(cls, value: object) -> str | None:
        return validate_lent_date(value)  # type: ignore[arg-type]


class PatchBookEditionRequest(BaseModel):
    """Partial update for edition attributes and cover URL (identity fields remain immutable)."""

    model_config = ConfigDict(extra="forbid")

    format: BookFormat | None = None
    language: str | None = Field(default=None, max_length=MAX_LANGUAGE_LENGTH)
    page_count: int | None = None
    duration_minutes: int | None = None
    publisher: str | None = Field(default=None, max_length=MAX_PUBLISHER_LENGTH)
    publish_date: str | None = Field(default=None, max_length=MAX_PUBLISH_DATE_LENGTH)
    literary_form: LiteraryForm | None = None
    genres: list[str] | None = None
    cover_url: str | None = None

    @field_validator("format", mode="before")
    @classmethod
    def _check_format(cls, value: object) -> BookFormat | None:
        return validate_book_format(value)  # type: ignore[arg-type]

    @field_validator("page_count", mode="before")
    @classmethod
    def _check_page_count(cls, value: object) -> int | None:
        return validate_page_count(value)  # type: ignore[arg-type]

    @field_validator("duration_minutes", mode="before")
    @classmethod
    def _check_duration_minutes(cls, value: object) -> int | None:
        return validate_duration_minutes(value)  # type: ignore[arg-type]

    @field_validator("literary_form", mode="before")
    @classmethod
    def _check_literary_form(cls, value: object) -> LiteraryForm | None:
        return validate_literary_form(value)  # type: ignore[arg-type]

    @field_validator("genres", mode="before")
    @classmethod
    def _check_genres(cls, value: object) -> list[str] | None:
        return _validate_bounded_str_list(value, field_name="genres")

    @field_validator("cover_url", mode="before")
    @classmethod
    def _check_cover_url(cls, value: object) -> str | None:
        return _validate_cover_url(value)


class TrackBookRequest(UpdateUserBookRequest):
    isbn: str | None = None
    # Manual metadata: required (`title`) when `isbn` is omitted, or fallback when lookup misses.
    title: str | None = Field(default=None, max_length=MAX_TITLE_LENGTH)
    authors: list[str] | None = None
    genres: list[str] | None = None
    publish_date: str | None = Field(default=None, max_length=MAX_PUBLISH_DATE_LENGTH)
    literary_form: LiteraryForm | None = None
    format: BookFormat | None = None
    page_count: int | None = None
    duration_minutes: int | None = None
    language: str | None = Field(default=None, max_length=MAX_LANGUAGE_LENGTH)
    publisher: str | None = Field(default=None, max_length=MAX_PUBLISHER_LENGTH)
    cover_url: str | None = None

    @field_validator("isbn", mode="before")
    @classmethod
    def _check_isbn(cls, value: object) -> str | None:
        return validate_optional_isbn(value)  # type: ignore[arg-type]

    @field_validator("authors", mode="before")
    @classmethod
    def _check_authors(cls, value: object) -> list[str] | None:
        return _validate_bounded_str_list(value, field_name="authors")

    @field_validator("genres", mode="before")
    @classmethod
    def _check_genres(cls, value: object) -> list[str] | None:
        return _validate_bounded_str_list(value, field_name="genres")

    @field_validator("literary_form", mode="before")
    @classmethod
    def _check_literary_form(cls, value: object) -> LiteraryForm | None:
        return validate_literary_form(value)  # type: ignore[arg-type]

    @field_validator("format", mode="before")
    @classmethod
    def _check_format(cls, value: object) -> BookFormat | None:
        return validate_book_format(value)  # type: ignore[arg-type]

    @field_validator("page_count", mode="before")
    @classmethod
    def _check_page_count(cls, value: object) -> int | None:
        return validate_page_count(value)  # type: ignore[arg-type]

    @field_validator("duration_minutes", mode="before")
    @classmethod
    def _check_duration_minutes(cls, value: object) -> int | None:
        return validate_duration_minutes(value)  # type: ignore[arg-type]

    @field_validator("cover_url", mode="before")
    @classmethod
    def _check_cover_url(cls, value: object) -> str | None:
        return _validate_cover_url(value)

    @model_validator(mode="after")
    def _check_isbn_or_title(self) -> TrackBookRequest:
        if self.isbn is None and (self.title is None or not self.title.strip()):
            raise ValueError("A non-empty title is required when isbn is not provided.")
        return self


class LinkEditionWorkRequest(BaseModel):
    work_id: int

    @field_validator("work_id", mode="before")
    @classmethod
    def _check_work_id(cls, value: object) -> int:
        return _validate_positive_work_id(value)


class MergeWorksRequest(BaseModel):
    source_work_id: int
    target_work_id: int

    @field_validator("source_work_id", "target_work_id", mode="before")
    @classmethod
    def _check_work_ids(cls, value: object) -> int:
        return _validate_positive_work_id(value)


class AnalyticsKpisResponse(BaseModel):
    total_tracked_editions: int
    distinct_works: int
    completed_editions: int
    completed_works: int
    currently_reading: int
    to_read: int
    abandoned: int
    total_rereads: int
    total_reads_including_rereads: int
    rated_count: int
    average_rating: float | None = None
    total_pages_read: int
    total_audio_minutes: int

    @classmethod
    def from_domain(cls, kpis: AnalyticsKpis) -> AnalyticsKpisResponse:
        return cls(
            total_tracked_editions=kpis.total_tracked_editions,
            distinct_works=kpis.distinct_works,
            completed_editions=kpis.completed_editions,
            completed_works=kpis.completed_works,
            currently_reading=kpis.currently_reading,
            to_read=kpis.to_read,
            abandoned=kpis.abandoned,
            total_rereads=kpis.total_rereads,
            total_reads_including_rereads=kpis.total_reads_including_rereads,
            rated_count=kpis.rated_count,
            average_rating=kpis.average_rating,
            total_pages_read=kpis.total_pages_read,
            total_audio_minutes=kpis.total_audio_minutes,
        )


class StatusCountResponse(BaseModel):
    status: ReadingStatus
    count: int

    @classmethod
    def from_domain(cls, item: StatusCount) -> StatusCountResponse:
        return cls(status=item.status, count=item.count)


class RatingBucketResponse(BaseModel):
    rating: int
    count: int

    @classmethod
    def from_domain(cls, item: RatingBucket) -> RatingBucketResponse:
        return cls(rating=item.rating, count=item.count)


class RankedEntityStatResponse(BaseModel):
    name: str
    work_count: int
    completed_work_count: int
    average_rating: float | None = None

    @classmethod
    def from_domain(cls, item: RankedEntityStat) -> RankedEntityStatResponse:
        return cls(
            name=item.name,
            work_count=item.work_count,
            completed_work_count=item.completed_work_count,
            average_rating=item.average_rating,
        )


class AnalyticsOverviewResponse(BaseModel):
    available_years: list[int] = Field(default_factory=list)
    selected_year: int | None = None
    kpis: AnalyticsKpisResponse
    status_breakdown: list[StatusCountResponse] = Field(default_factory=list)
    rating_distribution: list[RatingBucketResponse] = Field(default_factory=list)
    unrated_count: int
    top_genres: list[RankedEntityStatResponse] = Field(default_factory=list)
    top_authors: list[RankedEntityStatResponse] = Field(default_factory=list)

    @classmethod
    def from_domain(cls, overview: AnalyticsOverview) -> AnalyticsOverviewResponse:
        return cls(
            available_years=overview.available_years,
            selected_year=overview.selected_year,
            kpis=AnalyticsKpisResponse.from_domain(overview.kpis),
            status_breakdown=[
                StatusCountResponse.from_domain(item) for item in overview.status_breakdown
            ],
            rating_distribution=[
                RatingBucketResponse.from_domain(item) for item in overview.rating_distribution
            ],
            unrated_count=overview.unrated_count,
            top_genres=[RankedEntityStatResponse.from_domain(item) for item in overview.top_genres],
            top_authors=[
                RankedEntityStatResponse.from_domain(item) for item in overview.top_authors
            ],
        )


class MonthlyPacePointResponse(BaseModel):
    month: str
    completed_editions: int
    pages_read: int
    audio_minutes: int

    @classmethod
    def from_domain(cls, item: MonthlyPacePoint) -> MonthlyPacePointResponse:
        return cls(
            month=item.month,
            completed_editions=item.completed_editions,
            pages_read=item.pages_read,
            audio_minutes=item.audio_minutes,
        )


class YearlyPacePointResponse(BaseModel):
    year: int
    completed_editions: int
    completed_works: int
    pages_read: int
    audio_minutes: int
    average_rating: float | None = None

    @classmethod
    def from_domain(cls, item: YearlyPacePoint) -> YearlyPacePointResponse:
        return cls(
            year=item.year,
            completed_editions=item.completed_editions,
            completed_works=item.completed_works,
            pages_read=item.pages_read,
            audio_minutes=item.audio_minutes,
            average_rating=item.average_rating,
        )


class FormatStatResponse(BaseModel):
    format: str
    edition_count: int
    completed_count: int
    average_rating: float | None = None
    pages_read: int
    audio_minutes: int

    @classmethod
    def from_domain(cls, item: FormatStat) -> FormatStatResponse:
        return cls(
            format=item.format,
            edition_count=item.edition_count,
            completed_count=item.completed_count,
            average_rating=item.average_rating,
            pages_read=item.pages_read,
            audio_minutes=item.audio_minutes,
        )


class LiteraryFormStatResponse(BaseModel):
    literary_form: str
    work_count: int
    completed_work_count: int
    average_rating: float | None = None

    @classmethod
    def from_domain(cls, item: LiteraryFormStat) -> LiteraryFormStatResponse:
        return cls(
            literary_form=item.literary_form,
            work_count=item.work_count,
            completed_work_count=item.completed_work_count,
            average_rating=item.average_rating,
        )


class LanguageStatResponse(BaseModel):
    language: str
    edition_count: int
    completed_count: int

    @classmethod
    def from_domain(cls, item: LanguageStat) -> LanguageStatResponse:
        return cls(
            language=item.language,
            edition_count=item.edition_count,
            completed_count=item.completed_count,
        )


class RereadHighlightResponse(BaseModel):
    work_id: int | None = None
    title: str
    authors: list[str] = Field(default_factory=list)
    total_rereads: int
    best_rating: int | None = None

    @classmethod
    def from_domain(cls, item: RereadHighlight) -> RereadHighlightResponse:
        return cls(
            work_id=item.work_id,
            title=item.title,
            authors=item.authors,
            total_rereads=item.total_rereads,
            best_rating=item.best_rating,
        )


class GenreRatingInsightResponse(BaseModel):
    genre: str
    work_count: int
    rated_work_count: int
    average_rating: float

    @classmethod
    def from_domain(cls, item: GenreRatingInsight) -> GenreRatingInsightResponse:
        return cls(
            genre=item.genre,
            work_count=item.work_count,
            rated_work_count=item.rated_work_count,
            average_rating=item.average_rating,
        )


class SessionPacePointResponse(BaseModel):
    period: str
    period_start: str
    sessions_count: int
    pages_read: int
    duration_minutes: int
    audio_minutes: int

    @classmethod
    def from_domain(cls, item: SessionPacePoint) -> SessionPacePointResponse:
        return cls(
            period=item.period,
            period_start=item.period_start,
            sessions_count=item.sessions_count,
            pages_read=item.pages_read,
            duration_minutes=item.duration_minutes,
            audio_minutes=item.audio_minutes,
        )


class ReadingStreakStatsResponse(BaseModel):
    current_streak_days: int
    read_today: bool
    longest_streak_days: int
    active_reading_days: int
    total_sessions: int
    total_pages_logged: int
    total_minutes_logged: int
    average_pages_per_active_day: float | None = None
    last_session_date: str | None = None

    @classmethod
    def from_domain(cls, stats: ReadingStreakStats) -> ReadingStreakStatsResponse:
        return cls(
            current_streak_days=stats.current_streak_days,
            read_today=stats.read_today,
            longest_streak_days=stats.longest_streak_days,
            active_reading_days=stats.active_reading_days,
            total_sessions=stats.total_sessions,
            total_pages_logged=stats.total_pages_logged,
            total_minutes_logged=stats.total_minutes_logged,
            average_pages_per_active_day=stats.average_pages_per_active_day,
            last_session_date=stats.last_session_date,
        )


class ActiveBookProgressResponse(BaseModel):
    record_id: int
    title: str
    authors: list[str] = Field(default_factory=list)
    format: BookFormat | None = None
    page_count: int | None = None
    duration_minutes: int | None = None
    progress: ReadingProgressResponse | None = None

    @classmethod
    def from_domain(cls, item: ActiveBookProgress) -> ActiveBookProgressResponse:
        return cls(
            record_id=item.record_id,
            title=item.title,
            authors=item.authors,
            format=item.book_format,
            page_count=item.page_count,
            duration_minutes=item.duration_minutes,
            progress=(
                ReadingProgressResponse.from_domain(item.progress)
                if item.progress is not None
                else None
            ),
        )


class AnalyticsAdvancedResponse(BaseModel):
    available_years: list[int] = Field(default_factory=list)
    selected_year: int | None = None
    monthly_pace: list[MonthlyPacePointResponse] = Field(default_factory=list)
    undated_completed_count: int
    year_only_completed_count: int
    yearly_pace: list[YearlyPacePointResponse] = Field(default_factory=list)
    format_breakdown: list[FormatStatResponse] = Field(default_factory=list)
    literary_form_breakdown: list[LiteraryFormStatResponse] = Field(default_factory=list)
    language_breakdown: list[LanguageStatResponse] = Field(default_factory=list)
    reread_highlights: list[RereadHighlightResponse] = Field(default_factory=list)
    genre_rating_insights: list[GenreRatingInsightResponse] = Field(default_factory=list)
    session_activity: ReadingStreakStatsResponse
    weekly_session_pace: list[SessionPacePointResponse] = Field(default_factory=list)
    monthly_session_pace: list[SessionPacePointResponse] = Field(default_factory=list)
    active_books: list[ActiveBookProgressResponse] = Field(default_factory=list)

    @classmethod
    def from_domain(cls, advanced: AnalyticsAdvanced) -> AnalyticsAdvancedResponse:
        return cls(
            available_years=advanced.available_years,
            selected_year=advanced.selected_year,
            monthly_pace=[
                MonthlyPacePointResponse.from_domain(item) for item in advanced.monthly_pace
            ],
            undated_completed_count=advanced.undated_completed_count,
            year_only_completed_count=advanced.year_only_completed_count,
            yearly_pace=[
                YearlyPacePointResponse.from_domain(item) for item in advanced.yearly_pace
            ],
            format_breakdown=[
                FormatStatResponse.from_domain(item) for item in advanced.format_breakdown
            ],
            literary_form_breakdown=[
                LiteraryFormStatResponse.from_domain(item)
                for item in advanced.literary_form_breakdown
            ],
            language_breakdown=[
                LanguageStatResponse.from_domain(item) for item in advanced.language_breakdown
            ],
            reread_highlights=[
                RereadHighlightResponse.from_domain(item) for item in advanced.reread_highlights
            ],
            genre_rating_insights=[
                GenreRatingInsightResponse.from_domain(item)
                for item in advanced.genre_rating_insights
            ],
            session_activity=ReadingStreakStatsResponse.from_domain(advanced.session_activity),
            weekly_session_pace=[
                SessionPacePointResponse.from_domain(item) for item in advanced.weekly_session_pace
            ],
            monthly_session_pace=[
                SessionPacePointResponse.from_domain(item) for item in advanced.monthly_session_pace
            ],
            active_books=[
                ActiveBookProgressResponse.from_domain(item) for item in advanced.active_books
            ],
        )


class OAuthAccountResponse(BaseModel):
    provider: OAuthProvider
    provider_email: str | None = None
    linked_at: str | None = None

    @classmethod
    def from_domain(cls, account: OAuthAccount) -> OAuthAccountResponse:
        return cls(
            provider=account.provider,
            provider_email=account.provider_email,
            linked_at=account.created_at,
        )


class AuthUserResponse(BaseModel):
    id: str
    email: str | None = None
    username: str | None = None
    display_name: str | None = None
    role: UserRole
    tier: UserTier
    has_password: bool = False
    oauth_accounts: list[OAuthAccountResponse] = Field(default_factory=list)

    @classmethod
    def from_domain(cls, user: User) -> AuthUserResponse:
        return cls(
            id=user.id,
            email=user.email,
            username=user.username,
            display_name=user.display_name,
            role=user.role,
            tier=user.tier,
            has_password=user.has_password,
            oauth_accounts=[
                OAuthAccountResponse.from_domain(account) for account in user.oauth_accounts
            ],
        )


class CloudStatusResponse(BaseModel):
    official_cloud_mode: bool = False
    advanced_analytics_enabled: bool = True
    max_tracked_books: int | None = None
    tracked_books_count: int | None = None
    supporter_url: str | None = None


class AuthMeResponse(BaseModel):
    auth_enabled: bool
    authenticated: bool
    local_auth_enabled: bool = False
    allow_registration: bool = True
    providers: list[OAuthProvider] = Field(default_factory=list)
    user: AuthUserResponse | None = None
    cloud: CloudStatusResponse = Field(default_factory=CloudStatusResponse)


class LocalRegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str
    password: str
    email: str | None = None
    display_name: str | None = None

    @field_validator("username", mode="before")
    @classmethod
    def _check_username(cls, value: object) -> str:
        return normalize_username(value)  # type: ignore[arg-type]

    @field_validator("password", mode="before")
    @classmethod
    def _check_password(cls, value: object) -> str:
        return validate_password(value)  # type: ignore[arg-type]

    @field_validator("email", mode="before")
    @classmethod
    def _check_email(cls, value: object) -> str | None:
        return normalize_email(value)  # type: ignore[arg-type]

    @field_validator("display_name", mode="before")
    @classmethod
    def _check_display_name(cls, value: object) -> str | None:
        return normalize_display_name(value)  # type: ignore[arg-type]


class LocalLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    identifier: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("identifier")
    @classmethod
    def _check_identifier(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Username or email is required.")
        return cleaned


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str | None = Field(default=None, max_length=128)
    new_password: str

    @field_validator("new_password", mode="before")
    @classmethod
    def _check_new_password(cls, value: object) -> str:
        return validate_password(value)  # type: ignore[arg-type]


class OAuthLinkStartResponse(BaseModel):
    authorize_url: str


class UpdateUserTierRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tier: Literal["free", "pro"]


class PatchUserProfileRequest(BaseModel):
    """GDPR Art. 16 rectification payload for user profile fields."""

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = None

    @field_validator("display_name", mode="before")
    @classmethod
    def _check_display_name(cls, value: object) -> str | None:
        return normalize_display_name(value)  # type: ignore[arg-type]


class DeleteAccountRequest(BaseModel):
    """Explicit confirmation payload required for GDPR Art. 17 account erasure."""

    model_config = ConfigDict(extra="forbid")

    confirm: Literal["DELETE"]


class EditionOverrideExportResponse(BaseModel):
    book_id: int
    format: BookFormat | None = None
    language: str | None = None
    page_count: int | None = None
    duration_minutes: int | None = None
    publisher: str | None = None
    publish_date: str | None = None
    cover_url: str | None = None
    literary_form: LiteraryForm | None = None
    genres: list[str] | None = None
    updated_at: str | None = None

    @classmethod
    def from_domain(cls, override: EditionOverride) -> EditionOverrideExportResponse:
        return cls(
            book_id=override.book_id,
            format=override.format,
            language=override.language,
            page_count=override.page_count,
            duration_minutes=override.duration_minutes,
            publisher=override.publisher,
            publish_date=override.publish_date,
            cover_url=override.cover_url,
            literary_form=override.literary_form,
            genres=list(override.genres) if override.genres is not None else None,
            updated_at=override.updated_at,
        )


class UserBookExportItemResponse(BaseModel):
    record: UserBookResponse
    sessions: list[ReadingSessionResponse] = Field(default_factory=list)
    quotes: list[BookQuoteResponse] = Field(default_factory=list)

    @classmethod
    def from_domain(cls, item: UserBookExportEntry) -> UserBookExportItemResponse:
        return cls(
            record=UserBookResponse.from_domain(item.record),
            sessions=[ReadingSessionResponse.from_domain(s) for s in item.sessions],
            quotes=[BookQuoteResponse.from_domain(q) for q in item.quotes],
        )


class ReadingGoalResponse(BaseModel):
    year: int
    target_books: int | None = None
    target_pages: int | None = None
    target_listening_minutes: int | None = None
    created_at: str | None = None
    updated_at: str | None = None

    @classmethod
    def from_domain(cls, goal: ReadingGoal) -> ReadingGoalResponse:
        return cls(
            year=goal.year,
            target_books=goal.target_books,
            target_pages=goal.target_pages,
            target_listening_minutes=goal.target_listening_minutes,
            created_at=goal.created_at,
            updated_at=goal.updated_at,
        )


class GoalMetricProgressResponse(BaseModel):
    metric: GoalMetricName
    target: int
    actual: int
    remaining: int
    percent_complete: float
    bar_percent: float
    pace_status: GoalPaceStatus
    expected_to_date: float | None = None
    pace_delta: float | None = None
    needed_per_day: float | None = None
    needed_per_week: float | None = None

    @classmethod
    def from_domain(cls, item: GoalMetricProgress) -> GoalMetricProgressResponse:
        return cls(
            metric=item.metric,
            target=item.target,
            actual=item.actual,
            remaining=item.remaining,
            percent_complete=item.percent_complete,
            bar_percent=item.bar_percent,
            pace_status=item.pace_status,
            expected_to_date=item.expected_to_date,
            pace_delta=item.pace_delta,
            needed_per_day=item.needed_per_day,
            needed_per_week=item.needed_per_week,
        )


class AnnualGoalProgressResponse(BaseModel):
    year: int
    has_goal: bool
    goal: ReadingGoalResponse | None = None
    actual_books: int
    actual_pages: int
    actual_listening_minutes: int
    days_elapsed: int
    days_in_year: int
    days_remaining: int
    books: GoalMetricProgressResponse | None = None
    pages: GoalMetricProgressResponse | None = None
    listening_minutes: GoalMetricProgressResponse | None = None

    @classmethod
    def from_domain(cls, item: AnnualGoalProgress) -> AnnualGoalProgressResponse:
        return cls(
            year=item.year,
            has_goal=item.has_goal,
            goal=ReadingGoalResponse.from_domain(item.goal) if item.goal is not None else None,
            actual_books=item.actual_books,
            actual_pages=item.actual_pages,
            actual_listening_minutes=item.actual_listening_minutes,
            days_elapsed=item.days_elapsed,
            days_in_year=item.days_in_year,
            days_remaining=item.days_remaining,
            books=(
                GoalMetricProgressResponse.from_domain(item.books)
                if item.books is not None
                else None
            ),
            pages=(
                GoalMetricProgressResponse.from_domain(item.pages)
                if item.pages is not None
                else None
            ),
            listening_minutes=(
                GoalMetricProgressResponse.from_domain(item.listening_minutes)
                if item.listening_minutes is not None
                else None
            ),
        )


class ReadingGoalsListResponse(BaseModel):
    items: list[AnnualGoalProgressResponse] = Field(default_factory=list)


class UpsertReadingGoalRequest(BaseModel):
    """Payload to create, update, or clear (when all null) a user's annual reading goals."""

    model_config = ConfigDict(extra="forbid")

    target_books: int | None = None
    target_pages: int | None = None
    target_listening_minutes: int | None = None

    @field_validator("target_books", mode="before")
    @classmethod
    def _check_target_books(cls, value: object) -> int | None:
        return validate_target_books(value)  # type: ignore[arg-type]

    @field_validator("target_pages", mode="before")
    @classmethod
    def _check_target_pages(cls, value: object) -> int | None:
        return validate_target_pages(value)  # type: ignore[arg-type]

    @field_validator("target_listening_minutes", mode="before")
    @classmethod
    def _check_target_listening_minutes(cls, value: object) -> int | None:
        return validate_target_listening_minutes(value)  # type: ignore[arg-type]


class ReadingGoalExportResponse(BaseModel):
    year: int
    target_books: int | None = None
    target_pages: int | None = None
    target_listening_minutes: int | None = None
    created_at: str | None = None
    updated_at: str | None = None

    @classmethod
    def from_domain(cls, goal: ReadingGoal) -> ReadingGoalExportResponse:
        return cls(
            year=goal.year,
            target_books=goal.target_books,
            target_pages=goal.target_pages,
            target_listening_minutes=goal.target_listening_minutes,
            created_at=goal.created_at,
            updated_at=goal.updated_at,
        )


class UserDataExportResponse(BaseModel):
    """Portable GDPR Art. 15/20 JSON export of a user's complete personal reading archive."""

    exported_at: str
    schema_version: str
    profile: AuthUserResponse
    books: list[UserBookExportItemResponse] = Field(default_factory=list)
    edition_overrides: list[EditionOverrideExportResponse] = Field(default_factory=list)
    reading_goals: list[ReadingGoalExportResponse] = Field(default_factory=list)
    shelves: list[ShelfResponse] = Field(default_factory=list)

    @classmethod
    def from_domain(cls, export: UserDataExport) -> UserDataExportResponse:
        return cls(
            exported_at=export.exported_at,
            schema_version=export.schema_version,
            profile=AuthUserResponse.from_domain(export.user),
            books=[UserBookExportItemResponse.from_domain(b) for b in export.books],
            edition_overrides=[
                EditionOverrideExportResponse.from_domain(ov) for ov in export.edition_overrides
            ],
            reading_goals=[
                ReadingGoalExportResponse.from_domain(goal) for goal in export.reading_goals
            ],
            shelves=[ShelfResponse.from_domain(shelf) for shelf in export.shelves],
        )


def _validate_csv_text(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("csv_text must be a string.")
    if len(value) > MAX_CSV_BYTES or len(value.encode("utf-8")) > MAX_CSV_BYTES:
        raise ValueError(
            f"CSV content exceeds maximum allowed size of {MAX_CSV_BYTES // (1024 * 1024)} MiB."
        )
    if not value.lstrip("\ufeff").strip():
        raise ValueError("CSV content cannot be empty.")
    return value


class CsvImportPreviewRequest(BaseModel):
    """Payload to preview a CSV import before writing to the user's library."""

    model_config = ConfigDict(extra="forbid")

    csv_text: str

    @field_validator("csv_text", mode="before")
    @classmethod
    def _check_csv_text(cls, value: object) -> str:
        return _validate_csv_text(value)


class CsvImportPreviewRow(BaseModel):
    row_number: int
    title: str
    authors: list[str] = Field(default_factory=list)
    isbn: str | None = None
    status: ReadingStatus
    rating: int | None = None
    read_date: str | None = None
    is_duplicate: bool
    warnings: list[str] = Field(default_factory=list)


class CsvRowIssueResponse(BaseModel):
    row_number: int
    title: str | None = None
    reason: str


class CsvImportPreviewResponse(BaseModel):
    detected_format: CsvSourceFormat
    total_rows: int
    ready_to_import: int
    duplicate_count: int
    invalid_count: int
    missing_isbn_count: int
    ignored_custom_shelves_count: int
    sample_rows: list[CsvImportPreviewRow] = Field(default_factory=list)
    invalid_rows: list[CsvRowIssueResponse] = Field(default_factory=list)
    cloud_max_books: int | None = None
    cloud_remaining_slots: int | None = None


class CsvImportRequest(BaseModel):
    """Payload to execute a validated CSV import into the user's library."""

    model_config = ConfigDict(extra="forbid")

    csv_text: str
    update_existing: bool = False

    @field_validator("csv_text", mode="before")
    @classmethod
    def _check_csv_text(cls, value: object) -> str:
        return _validate_csv_text(value)


class CsvImportResponse(BaseModel):
    detected_format: CsvSourceFormat
    imported_count: int
    updated_count: int
    skipped_duplicates_count: int
    skipped_quota_count: int
    invalid_count: int
    enrichable_record_ids: list[int] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class CsvEnrichRequest(BaseModel):
    """Payload to enrich a bounded batch of imported book records from external providers."""

    model_config = ConfigDict(extra="forbid")

    record_ids: list[int]

    @field_validator("record_ids", mode="before")
    @classmethod
    def _check_record_ids(cls, value: object) -> list[int]:
        if not isinstance(value, list):
            raise ValueError("record_ids must be a list of positive integers.")
        if not 1 <= len(value) <= MAX_ENRICH_BATCH:
            raise ValueError(
                f"record_ids must contain between 1 and {MAX_ENRICH_BATCH} record IDs."
            )
        result: list[int] = []
        for item in value:
            if isinstance(item, bool) or not isinstance(item, int) or not 1 <= item <= MAX_DB_ID:
                raise ValueError(f"Record IDs must be integers between 1 and {MAX_DB_ID}.")
            result.append(item)
        return result


class CsvEnrichResponse(BaseModel):
    processed_count: int
    enriched_count: int
    not_found_count: int
    provider_unavailable: bool = False
    provider_error: str | None = None


def _validate_backup_json_text(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("json_text must be a string.")
    if len(value) > MAX_BACKUP_JSON_BYTES or len(value.encode("utf-8")) > MAX_BACKUP_JSON_BYTES:
        raise ValueError(
            "Backup JSON content exceeds maximum allowed size of "
            f"{MAX_BACKUP_JSON_BYTES // (1024 * 1024)} MiB."
        )
    if not value.lstrip("\ufeff").strip():
        raise ValueError("Backup JSON content cannot be empty.")
    return value


class JsonBackupPreviewRequest(BaseModel):
    """Payload to preview a Leafline JSON backup archive before restoring."""

    model_config = ConfigDict(extra="forbid")

    json_text: str

    @field_validator("json_text", mode="before")
    @classmethod
    def _check_json_text(cls, value: object) -> str:
        return _validate_backup_json_text(value)


class JsonBackupPreviewEntry(BaseModel):
    entry_index: int
    title: str
    authors: list[str] = Field(default_factory=list)
    isbn: str | None = None
    status: ReadingStatus
    rating: int | None = None
    read_date: str | None = None
    session_count: int = 0
    has_user_override: bool = False
    is_duplicate: bool
    warnings: list[str] = Field(default_factory=list)


class JsonBackupIssueResponse(BaseModel):
    entry_index: int
    title: str | None = None
    reason: str


class JsonBackupPreviewResponse(BaseModel):
    schema_version: str
    exported_at: str | None = None
    total_books: int
    ready_to_import: int
    duplicate_count: int
    invalid_count: int
    total_sessions: int
    overrides_count: int
    total_goals: int = 0
    existing_goals_count: int = 0
    total_shelves: int = 0
    total_quotes: int = 0
    sample_entries: list[JsonBackupPreviewEntry] = Field(default_factory=list)
    invalid_entries: list[JsonBackupIssueResponse] = Field(default_factory=list)
    cloud_max_books: int | None = None
    cloud_remaining_slots: int | None = None


class JsonBackupRestoreRequest(BaseModel):
    """Payload to merge a validated Leafline JSON backup archive into the user's library."""

    model_config = ConfigDict(extra="forbid")

    json_text: str
    update_existing: bool = False

    @field_validator("json_text", mode="before")
    @classmethod
    def _check_json_text(cls, value: object) -> str:
        return _validate_backup_json_text(value)


class JsonBackupRestoreResponse(BaseModel):
    schema_version: str
    imported_books_count: int
    updated_books_count: int
    skipped_duplicates_count: int
    skipped_quota_count: int
    invalid_count: int
    sessions_restored_count: int
    sessions_skipped_count: int
    overrides_restored_count: int
    goals_restored_count: int = 0
    goals_skipped_count: int = 0
    shelves_restored_count: int = 0
    quotes_restored_count: int = 0
    quotes_skipped_count: int = 0
    warnings: list[str] = Field(default_factory=list)


class UpdateStatusResponse(BaseModel):
    current_version: str
    latest_version: str | None = None
    update_available: bool = False
    check_enabled: bool = True
    status: Literal["up_to_date", "update_available", "disabled", "unavailable"]
    release_url: str | None = None
    published_at: str | None = None
    checked_at: str | None = None
    can_trigger_update: bool = False
    error_message: str | None = None


class UpdateApplyResponse(BaseModel):
    triggered: bool
    message: str
