from dataclasses import dataclass, field
from typing import Literal

ReadingStatus = Literal["to_read", "reading", "completed", "abandoned"]
LiteraryForm = Literal[
    "novel",
    "short_stories",
    "poetry",
    "essay",
    "drama",
    "graphic_novel",
    "biography",
    "non_fiction",
    "other",
]
BookFormat = Literal["paperback", "hardcover", "ebook", "audiobook", "other"]
CatalogSource = Literal["open_library", "google_books", "manual"]
UserTier = Literal["free", "pro", "self_hosted"]
UserRole = Literal["user", "admin"]
OAuthProvider = Literal["github", "google"]
ShelfColor = Literal["sage", "amber", "terracotta", "slate", "plum", "ocean"]


@dataclass(frozen=True)
class OAuthAccount:
    provider: OAuthProvider
    provider_user_id: str
    provider_email: str | None = None
    created_at: str | None = None


@dataclass(frozen=True)
class User:
    id: str
    email: str | None = None
    username: str | None = None
    display_name: str | None = None
    role: UserRole = "user"
    tier: UserTier = "self_hosted"
    created_at: str | None = None
    oauth_accounts: tuple[OAuthAccount, ...] = ()
    has_password: bool = False
    token_version: int = 1


@dataclass
class Book:
    isbn: str | None
    title: str
    authors: list[str | None] = field(default_factory=list)
    genres: list[str] | None = field(default_factory=list)
    publish_date: str | None = None
    work_id: str | None = None
    cover_url: str | None = None
    literary_form: LiteraryForm | None = None
    format: BookFormat | None = None
    language: str | None = None
    publisher: str | None = None
    page_count: int | None = None
    duration_minutes: int | None = None
    source: CatalogSource = "manual"
    created_by_user_id: str | None = None


@dataclass
class Work:
    id: int
    canonical_title: str
    authors: list[str] = field(default_factory=list)
    genres: list[str] = field(default_factory=list)
    first_publish_date: str | None = None
    external_key: str | None = None
    match_key: str = ""
    literary_form: LiteraryForm | None = None


@dataclass
class WorkRanking:
    work: Work
    edition_count: int
    tracked_editions: int
    best_rating: int | None
    average_rating: float | None
    total_rereads: int
    isbns: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ReadingSession:
    id: int
    user_book_id: int
    session_date: str
    pages_read: int | None = None
    current_page: int | None = None
    duration_minutes: int | None = None
    current_chapter: str | None = None
    notes: str | None = None
    created_at: str | None = None


@dataclass(frozen=True)
class ReadingProgress:
    session_count: int = 0
    latest_page: int | None = None
    latest_chapter: str | None = None
    total_pages_logged: int = 0
    total_minutes_logged: int = 0
    last_session_date: str | None = None
    progress_percent: float | None = None


def compute_reading_progress(
    *,
    session_count: int,
    latest_page: int | None,
    latest_chapter: str | None,
    total_pages_logged: int,
    total_minutes_logged: int,
    last_session_date: str | None,
    book_format: BookFormat | None,
    page_count: int | None,
    duration_minutes: int | None,
) -> ReadingProgress:
    progress_percent: float | None = None
    if book_format == "audiobook":
        if duration_minutes and duration_minutes > 0 and total_minutes_logged > 0:
            progress_percent = round(
                min(100.0, (total_minutes_logged / duration_minutes) * 100.0), 1
            )
    else:
        if page_count and page_count > 0:
            if latest_page is not None:
                progress_percent = round(min(100.0, (latest_page / page_count) * 100.0), 1)
            elif total_pages_logged > 0:
                progress_percent = round(min(100.0, (total_pages_logged / page_count) * 100.0), 1)
        elif (
            book_format is None
            and duration_minutes
            and duration_minutes > 0
            and total_minutes_logged > 0
        ):
            progress_percent = round(
                min(100.0, (total_minutes_logged / duration_minutes) * 100.0), 1
            )

    return ReadingProgress(
        session_count=session_count,
        latest_page=latest_page,
        latest_chapter=latest_chapter,
        total_pages_logged=total_pages_logged,
        total_minutes_logged=total_minutes_logged,
        last_session_date=last_session_date,
        progress_percent=progress_percent,
    )


@dataclass(frozen=True)
class EditionOverride:
    user_id: str
    book_id: int
    format: BookFormat | None = None
    language: str | None = None
    page_count: int | None = None
    duration_minutes: int | None = None
    publisher: str | None = None
    publish_date: str | None = None
    cover_url: str | None = None
    literary_form: LiteraryForm | None = None
    genres: tuple[str, ...] | None = None
    updated_at: str | None = None


@dataclass(frozen=True)
class Shelf:
    id: int
    user_id: str
    name: str
    slug: str
    color: ShelfColor | None = None
    book_count: int = 0
    created_at: str | None = None


@dataclass(frozen=True)
class BookQuote:
    id: int
    user_book_id: int
    quote_text: str
    page_number: int | None = None
    chapter: str | None = None
    note: str | None = None
    created_at: str | None = None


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
    lent_to: str | None = None
    lent_date: str | None = None
    shelves: list[Shelf] = field(default_factory=list)
    progress: ReadingProgress | None = None
    has_user_override: bool = False


@dataclass(frozen=True)
class UserBookExportEntry:
    record: UserBook
    sessions: tuple[ReadingSession, ...] = ()
    quotes: tuple[BookQuote, ...] = ()


@dataclass(frozen=True)
class ReadingGoal:
    user_id: str
    year: int
    target_books: int | None = None
    target_pages: int | None = None
    target_listening_minutes: int | None = None
    created_at: str | None = None
    updated_at: str | None = None


@dataclass(frozen=True)
class UserDataExport:
    exported_at: str
    schema_version: str
    user: User
    books: tuple[UserBookExportEntry, ...] = ()
    edition_overrides: tuple[EditionOverride, ...] = ()
    reading_goals: tuple[ReadingGoal, ...] = ()
    shelves: tuple[Shelf, ...] = ()
