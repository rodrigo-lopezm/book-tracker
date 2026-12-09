from dataclasses import dataclass, field
from typing import Literal

ReadingStatus = Literal["to_read", "reading", "completed", "abandoned"]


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
