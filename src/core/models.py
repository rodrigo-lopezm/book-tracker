from dataclasses import dataclass, field
from typing import Literal

ReadingStatus = Literal["to_read", "reading", "completed", "abandoned"]
BookFormat = Literal["Paperback", "Hardcover", "E-book", "Audiobook", "Other"]


@dataclass
class Book:
    isbn: str
    title: str
    authors: list[str | None] = field(default_factory=list)
    genres: list[str] | None = field(default_factory=list)
    publish_date: str | None = None
    work_id: str | None = None
    cover_url: str | None = None
    literary_form: str | None = None
    format: BookFormat | None = None
    language: str | None = None
    publisher: str | None = None


@dataclass
class Work:
    id: int
    canonical_title: str
    authors: list[str] = field(default_factory=list)
    genres: list[str] = field(default_factory=list)
    first_publish_date: str | None = None
    external_key: str | None = None
    match_key: str = ""


@dataclass
class WorkRanking:
    work: Work
    edition_count: int
    tracked_editions: int
    best_rating: int | None
    average_rating: float | None
    total_rereads: int
    isbns: list[str] = field(default_factory=list)


@dataclass
class UserBook:
    id: int
    user_id: str
    book: Book
    status: ReadingStatus
    rating: int | None = None
    rereads: int = 0
    notes: str | None = None
    read_date: str | None = None
