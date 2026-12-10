from __future__ import annotations

from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field, field_validator

from src.core.models import Book, ReadingStatus, UserBook, Work, WorkRanking
from src.core.utils import to_isbn13, validate_isbn
from src.core.validators import (
    validate_rating,
    validate_read_date,
    validate_reading_status,
    validate_rereads,
)

T = TypeVar("T")


def _validate_positive_work_id(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError("Work ID must be a positive integer.")
    return value


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"


class PaginatedResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int


class BookResponse(BaseModel):
    isbn: str
    title: str
    authors: list[str]
    genres: list[str] | None = None
    publish_date: str | None = None
    work_id: str | None = None
    cover_url: str | None = None
    language: str | None = None
    publisher: str | None = None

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
            language=book.language,
            publisher=book.publisher,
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


class WorkResponse(BaseModel):
    id: int
    canonical_title: str
    authors: list[str]
    genres: list[str]
    first_publish_date: str | None = None
    external_key: str | None = None
    match_key: str = ""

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
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Notes must be a string or None.")
        return value.strip() or None

    @field_validator("read_date", mode="before")
    @classmethod
    def _check_read_date(cls, value: object) -> str | None:
        return validate_read_date(value)  # type: ignore[arg-type]


class TrackBookRequest(UpdateUserBookRequest):
    isbn: str
    # Optional manual fallback metadata used only when local catalog & external providers miss.
    title: str | None = None
    authors: list[str] | None = None
    genres: list[str] | None = None
    publish_date: str | None = None
    language: str | None = None
    publisher: str | None = None
    cover_url: str | None = None

    @field_validator("isbn", mode="before")
    @classmethod
    def _check_isbn(cls, value: object) -> str:
        if not isinstance(value, str) or not validate_isbn(value):
            raise ValueError("ISBN must be a valid ISBN-10 or ISBN-13.")
        return to_isbn13(value)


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
