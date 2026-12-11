from __future__ import annotations

from typing import Generic, Literal, TypeVar
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator

from src.core.models import (
    Book,
    BookFormat,
    CatalogSource,
    LiteraryForm,
    ReadingStatus,
    UserBook,
    Work,
    WorkRanking,
)
from src.core.validators import (
    validate_book_format,
    validate_duration_minutes,
    validate_literary_form,
    validate_optional_isbn,
    validate_page_count,
    validate_rating,
    validate_read_date,
    validate_reading_status,
    validate_rereads,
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
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError("Work ID must be a positive integer.")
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


class UserBookResponse(BaseModel):
    id: int
    user_id: str
    book: BookResponse
    status: ReadingStatus
    rating: int | None = None
    rereads: int = 0
    notes: str | None = None
    read_date: str | None = None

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
        )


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


class PatchUserBookRequest(BaseModel):
    status: ReadingStatus | None = None
    rating: int | None = None
    rereads: int | None = None
    notes: str | None = None
    read_date: str | None = None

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
