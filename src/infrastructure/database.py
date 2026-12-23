import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Any, Self, cast

from src.core.analytics import AnalyticsEntry, AnalyticsSession
from src.core.errors import (
    EmailAlreadyExistsError,
    LastAuthMethodError,
    OAuthAccountConflictError,
    ProviderUnavailableError,
    ShelfAlreadyExistsError,
    UsernameAlreadyExistsError,
)
from src.core.interfaces import (
    DEFAULT_PAGE_LIMIT,
    MAX_PAGE_LIMIT,
    UNSET,
    BookProvider,
    BookRepository,
    _UnsetType,
)
from src.core.models import (
    Book,
    BookFormat,
    BookQuote,
    CatalogSource,
    EditionOverride,
    LiteraryForm,
    OAuthAccount,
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
    Work,
    WorkRanking,
    compute_reading_progress,
)
from src.core.normalizers import (
    build_work_match_key,
    normalize_authors,
    normalize_book,
    normalize_book_format,
    normalize_genre_filter,
    normalize_genres,
    normalize_language,
    normalize_literary_form,
    normalize_publish_date,
    normalize_publisher,
    normalize_title,
    normalize_work_key,
)
from src.core.utils import clean_isbn, to_isbn13, validate_isbn
from src.core.validators import (
    MAX_DB_ID,
    MAX_PAGE_NUMBER,
    MAX_PAGE_OFFSET,
    MAX_SHELVES_PER_BOOK,
    MAX_SHELVES_PER_USER,
    normalize_display_name,
    normalize_email,
    normalize_username,
    slugify_shelf_name,
    validate_book_format,
    validate_book_quote_fields,
    validate_catalog_source,
    validate_cover_url,
    validate_duration_minutes,
    validate_goal_year,
    validate_lent_date,
    validate_lent_to,
    validate_literary_form,
    validate_notes,
    validate_oauth_provider,
    validate_optional_isbn,
    validate_page_count,
    validate_rating,
    validate_read_date,
    validate_reading_goal_fields,
    validate_reading_session_fields,
    validate_reading_status,
    validate_rereads,
    validate_shelf_color,
    validate_shelf_name,
    validate_user_role,
    validate_user_tier,
)

DEFAULT_DATABASE_PATH = Path("data") / "books.db"
_SQLITE_SCHEMA_VERSION = 5

_LITERARY_FORM_SQL_VALUES = (
    "'novel', 'short_stories', 'poetry', 'essay', 'drama', "
    "'graphic_novel', 'biography', 'non_fiction', 'other'"
)
_BOOK_FORMAT_SQL_VALUES = "'paperback', 'hardcover', 'ebook', 'audiobook', 'other'"
_CATALOG_SOURCE_SQL_VALUES = "'open_library', 'google_books', 'manual'"
_USER_ROLE_SQL_VALUES = "'user', 'admin'"
_OAUTH_PROVIDER_SQL_VALUES = "'github', 'google'"
_SHELF_COLOR_SQL_VALUES = "'sage', 'amber', 'terracotta', 'slate', 'plum', 'ocean'"

_USER_BOOK_ORDER_BY: dict[tuple[str, str], str] = {
    ("title", "asc"): "books_catalog.title COLLATE NOCASE ASC, user_books.id ASC",
    ("title", "desc"): "books_catalog.title COLLATE NOCASE DESC, user_books.id ASC",
    ("author", "asc"): (
        "(json_extract(books_catalog.authors, '$[0]') IS NULL) ASC, "
        "json_extract(books_catalog.authors, '$[0]') COLLATE NOCASE ASC, "
        "books_catalog.title COLLATE NOCASE ASC, user_books.id ASC"
    ),
    ("author", "desc"): (
        "(json_extract(books_catalog.authors, '$[0]') IS NULL) ASC, "
        "json_extract(books_catalog.authors, '$[0]') COLLATE NOCASE DESC, "
        "books_catalog.title COLLATE NOCASE ASC, user_books.id ASC"
    ),
    ("rating", "asc"): (
        "(user_books.rating IS NULL) ASC, user_books.rating ASC, "
        "books_catalog.title COLLATE NOCASE ASC, user_books.id ASC"
    ),
    ("rating", "desc"): (
        "(user_books.rating IS NULL) ASC, user_books.rating DESC, "
        "books_catalog.title COLLATE NOCASE ASC, user_books.id ASC"
    ),
    ("status", "asc"): (
        "user_books.status ASC, books_catalog.title COLLATE NOCASE ASC, user_books.id ASC"
    ),
    ("status", "desc"): (
        "user_books.status DESC, books_catalog.title COLLATE NOCASE ASC, user_books.id ASC"
    ),
    ("read_date", "asc"): (
        "(user_books.read_date IS NULL) ASC, user_books.read_date ASC, "
        "books_catalog.title COLLATE NOCASE ASC, user_books.id ASC"
    ),
    ("read_date", "desc"): (
        "(user_books.read_date IS NULL) ASC, user_books.read_date DESC, "
        "books_catalog.title COLLATE NOCASE ASC, user_books.id ASC"
    ),
    ("publish_date", "asc"): (
        "(COALESCE(ubo.publish_date, books_catalog.publish_date) IS NULL) ASC, "
        "COALESCE(ubo.publish_date, books_catalog.publish_date) ASC, "
        "books_catalog.title COLLATE NOCASE ASC, user_books.id ASC"
    ),
    ("publish_date", "desc"): (
        "(COALESCE(ubo.publish_date, books_catalog.publish_date) IS NULL) ASC, "
        "COALESCE(ubo.publish_date, books_catalog.publish_date) DESC, "
        "books_catalog.title COLLATE NOCASE ASC, user_books.id ASC"
    ),
    ("rereads", "asc"): (
        "user_books.rereads ASC, books_catalog.title COLLATE NOCASE ASC, user_books.id ASC"
    ),
    ("rereads", "desc"): (
        "user_books.rereads DESC, books_catalog.title COLLATE NOCASE ASC, user_books.id ASC"
    ),
    ("created_at", "asc"): "books_catalog.created_at ASC, user_books.id ASC",
    ("created_at", "desc"): "books_catalog.created_at DESC, user_books.id DESC",
}


def _escape_like_pattern(raw: str) -> str:
    escaped = raw.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _is_positive_id(value: int) -> bool:
    return not isinstance(value, bool) and isinstance(value, int) and 1 <= value <= MAX_DB_ID


_MIN_ISBN_FRAGMENT_LENGTH = 4


def _extract_isbn_search_terms(raw: str) -> tuple[str | None, str | None]:
    """Return (exact_isbn13, isbn_like_fragment) if raw looks like an ISBN or 4+ digit prefix."""
    cleaned = clean_isbn(raw)
    if not cleaned:
        return None, None
    exact_isbn13 = to_isbn13(cleaned) if validate_isbn(cleaned) else None
    is_isbn_fragment = len(cleaned) >= _MIN_ISBN_FRAGMENT_LENGTH and (
        (cleaned.isascii() and cleaned.isdigit())
        or (
            len(cleaned) == 10
            and cleaned[:9].isascii()
            and cleaned[:9].isdigit()
            and cleaned[9] in {"X", "x"}
        )
    )
    fragment = cleaned if is_isbn_fragment else None
    return exact_isbn13, fragment


def _validate_pagination(limit: int, offset: int) -> tuple[int, int]:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_PAGE_LIMIT:
        raise ValueError(f"limit must be an integer between 1 and {MAX_PAGE_LIMIT}.")
    if (
        isinstance(offset, bool)
        or not isinstance(offset, int)
        or not 0 <= offset <= MAX_PAGE_OFFSET
    ):
        raise ValueError(f"offset must be an integer between 0 and {MAX_PAGE_OFFSET}.")
    return limit, offset


@dataclass(frozen=True)
class CatalogNormalizationSummary:
    editions_scanned: int = 0
    editions_updated: int = 0
    editions_refreshed: int = 0
    works_updated: int = 0
    works_merged: int = 0
    skipped_isbn_conflicts: int = 0
    dry_run: bool = False


_BOOKS_CATALOG_TABLE_DDL = f"""
CREATE TABLE {{table_name}} (
    id INTEGER PRIMARY KEY,
    isbn TEXT UNIQUE CHECK (isbn IS NULL OR LENGTH(TRIM(isbn)) > 0),
    work_id INTEGER REFERENCES works(id),
    title TEXT NOT NULL,
    authors TEXT NOT NULL,
    genres TEXT,
    publish_date TEXT,
    format TEXT CHECK (
        format IS NULL OR format IN ({_BOOK_FORMAT_SQL_VALUES})
    ),
    page_count INTEGER CHECK (page_count IS NULL OR page_count > 0),
    duration_minutes INTEGER CHECK (duration_minutes IS NULL OR duration_minutes > 0),
    language TEXT,
    publisher TEXT,
    cover_url TEXT,
    source TEXT NOT NULL DEFAULT 'manual' CHECK (
        source IN ({_CATALOG_SOURCE_SQL_VALUES})
    ),
    created_by_user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""

_USER_BOOKS_TABLE_DDL = """
CREATE TABLE {table_name} (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id INTEGER NOT NULL REFERENCES books_catalog(id) ON DELETE RESTRICT,
    status TEXT NOT NULL DEFAULT 'to_read',
    rating INTEGER CHECK (rating IS NULL OR (rating BETWEEN 0 AND 10)),
    rereads INTEGER NOT NULL DEFAULT 0 CHECK (rereads >= 0),
    notes TEXT,
    read_date TEXT,
    lent_to TEXT,
    lent_date TEXT CHECK (lent_date IS NULL OR LENGTH(TRIM(lent_date)) = 10),
    UNIQUE(user_id, book_id)
)
"""

_FTS_TRIGGERS_SQL = """
CREATE TRIGGER IF NOT EXISTS books_catalog_ai AFTER INSERT ON books_catalog BEGIN
    INSERT INTO books_catalog_fts(rowid, title) VALUES (new.id, new.title);
END;

CREATE TRIGGER IF NOT EXISTS books_catalog_ad AFTER DELETE ON books_catalog BEGIN
    INSERT INTO books_catalog_fts(books_catalog_fts, rowid, title)
    VALUES ('delete', old.id, old.title);
END;

CREATE TRIGGER IF NOT EXISTS books_catalog_au AFTER UPDATE OF title ON books_catalog BEGIN
    INSERT INTO books_catalog_fts(books_catalog_fts, rowid, title)
    VALUES ('delete', old.id, old.title);
    INSERT INTO books_catalog_fts(rowid, title) VALUES (new.id, new.title);
END;
"""

_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE,
    username TEXT,
    display_name TEXT,
    password_hash TEXT,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ({_USER_ROLE_SQL_VALUES})),
    tier TEXT NOT NULL DEFAULT 'self_hosted' CHECK (tier IN ('free', 'pro', 'self_hosted')),
    token_version INTEGER NOT NULL DEFAULT 1 CHECK (token_version >= 1),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_oauth_accounts (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider TEXT NOT NULL CHECK (provider IN ({_OAUTH_PROVIDER_SQL_VALUES})),
    provider_user_id TEXT NOT NULL CHECK (LENGTH(TRIM(provider_user_id)) > 0),
    provider_email TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(provider, provider_user_id),
    UNIQUE(user_id, provider)
);

CREATE INDEX IF NOT EXISTS idx_user_oauth_accounts_user_id
    ON user_oauth_accounts(user_id);

CREATE TABLE IF NOT EXISTS works (
    id INTEGER PRIMARY KEY,
    external_key TEXT UNIQUE,
    match_key TEXT NOT NULL DEFAULT '',
    canonical_title TEXT NOT NULL,
    authors TEXT NOT NULL,
    genres TEXT NOT NULL DEFAULT '[]',
    first_publish_date TEXT,
    literary_form TEXT CHECK (
        literary_form IS NULL OR literary_form IN ({_LITERARY_FORM_SQL_VALUES})
    ),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_works_match_key ON works(match_key);

{_BOOKS_CATALOG_TABLE_DDL.format(table_name="IF NOT EXISTS books_catalog")};

{_USER_BOOKS_TABLE_DDL.format(table_name="IF NOT EXISTS user_books")};

CREATE UNIQUE INDEX IF NOT EXISTS idx_user_books_user_book ON user_books(user_id, book_id);
CREATE INDEX IF NOT EXISTS idx_user_books_user_id ON user_books(user_id);
CREATE INDEX IF NOT EXISTS idx_user_books_book_id ON user_books(book_id);
CREATE INDEX IF NOT EXISTS idx_user_books_rating ON user_books(rating);

CREATE TABLE IF NOT EXISTS reading_sessions (
    id INTEGER PRIMARY KEY,
    user_book_id INTEGER NOT NULL REFERENCES user_books(id) ON DELETE CASCADE,
    session_date TEXT NOT NULL CHECK (LENGTH(TRIM(session_date)) = 10),
    pages_read INTEGER CHECK (pages_read IS NULL OR pages_read > 0),
    current_page INTEGER CHECK (current_page IS NULL OR current_page >= 0),
    duration_minutes INTEGER CHECK (duration_minutes IS NULL OR duration_minutes > 0),
    current_chapter TEXT,
    notes TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_reading_sessions_user_book_date
    ON reading_sessions(user_book_id, session_date DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_reading_sessions_date
    ON reading_sessions(session_date);

CREATE TABLE IF NOT EXISTS user_book_overrides (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id INTEGER NOT NULL REFERENCES books_catalog(id) ON DELETE CASCADE,
    format TEXT CHECK (format IS NULL OR format IN ({_BOOK_FORMAT_SQL_VALUES})),
    language TEXT,
    page_count INTEGER CHECK (page_count IS NULL OR page_count > 0),
    duration_minutes INTEGER CHECK (duration_minutes IS NULL OR duration_minutes > 0),
    publisher TEXT,
    publish_date TEXT,
    cover_url TEXT,
    literary_form TEXT CHECK (
        literary_form IS NULL OR literary_form IN ({_LITERARY_FORM_SQL_VALUES})
    ),
    genres TEXT,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, book_id)
);

CREATE INDEX IF NOT EXISTS idx_user_book_overrides_book_id
    ON user_book_overrides(book_id);
CREATE INDEX IF NOT EXISTS idx_user_book_overrides_user_id
    ON user_book_overrides(user_id);

CREATE TABLE IF NOT EXISTS reading_goals (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    year INTEGER NOT NULL CHECK (year BETWEEN 1900 AND 2999),
    target_books INTEGER CHECK (target_books IS NULL OR (target_books BETWEEN 1 AND 10000)),
    target_pages INTEGER CHECK (target_pages IS NULL OR (target_pages BETWEEN 1 AND 10000000)),
    target_listening_minutes INTEGER CHECK (
        target_listening_minutes IS NULL OR (target_listening_minutes BETWEEN 1 AND 525600)
    ),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, year),
    CHECK (
        target_books IS NOT NULL
        OR target_pages IS NOT NULL
        OR target_listening_minutes IS NOT NULL
    )
);

CREATE INDEX IF NOT EXISTS idx_reading_goals_user_year
    ON reading_goals(user_id, year DESC);

CREATE TABLE IF NOT EXISTS user_shelves (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL CHECK (LENGTH(TRIM(name)) > 0),
    slug TEXT NOT NULL CHECK (LENGTH(TRIM(slug)) > 0),
    color TEXT CHECK (color IS NULL OR color IN ({_SHELF_COLOR_SQL_VALUES})),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, slug)
);

CREATE INDEX IF NOT EXISTS idx_user_shelves_user_id
    ON user_shelves(user_id);

CREATE TABLE IF NOT EXISTS user_book_shelves (
    user_book_id INTEGER NOT NULL REFERENCES user_books(id) ON DELETE CASCADE,
    shelf_id INTEGER NOT NULL REFERENCES user_shelves(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_book_id, shelf_id)
);

CREATE INDEX IF NOT EXISTS idx_user_book_shelves_shelf_id
    ON user_book_shelves(shelf_id);

CREATE TABLE IF NOT EXISTS book_quotes (
    id INTEGER PRIMARY KEY,
    user_book_id INTEGER NOT NULL REFERENCES user_books(id) ON DELETE CASCADE,
    quote_text TEXT NOT NULL CHECK (LENGTH(TRIM(quote_text)) > 0),
    page_number INTEGER CHECK (page_number IS NULL OR page_number > 0),
    chapter TEXT,
    note TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_book_quotes_user_book_id
    ON book_quotes(user_book_id, id DESC);

CREATE VIRTUAL TABLE IF NOT EXISTS books_catalog_fts
USING fts5(title, content='books_catalog', content_rowid='id');

{_FTS_TRIGGERS_SQL}
"""

_BOOK_SELECT = """
SELECT books_catalog.isbn,
       books_catalog.title,
       books_catalog.authors,
       books_catalog.genres,
       books_catalog.publish_date,
       works.literary_form AS literary_form,
       books_catalog.format,
       books_catalog.page_count,
       books_catalog.duration_minutes,
       books_catalog.language,
       books_catalog.publisher,
       books_catalog.cover_url,
       books_catalog.source,
       books_catalog.created_by_user_id,
       works.external_key AS work_external_key
FROM books_catalog
LEFT JOIN works ON works.id = books_catalog.work_id
"""

_USER_BOOK_EDITION_SELECT = """
SELECT books_catalog.isbn,
       books_catalog.title,
       books_catalog.authors,
       COALESCE(ubo.genres, books_catalog.genres) AS genres,
       COALESCE(ubo.publish_date, books_catalog.publish_date) AS publish_date,
       COALESCE(ubo.literary_form, works.literary_form) AS literary_form,
       COALESCE(ubo.format, books_catalog.format) AS format,
       COALESCE(ubo.page_count, books_catalog.page_count) AS page_count,
       COALESCE(ubo.duration_minutes, books_catalog.duration_minutes) AS duration_minutes,
       COALESCE(ubo.language, books_catalog.language) AS language,
       COALESCE(ubo.publisher, books_catalog.publisher) AS publisher,
       COALESCE(ubo.cover_url, books_catalog.cover_url) AS cover_url,
       books_catalog.source,
       books_catalog.created_by_user_id,
       works.external_key AS work_external_key
FROM books_catalog
LEFT JOIN works ON works.id = books_catalog.work_id
LEFT JOIN user_book_overrides ubo
       ON ubo.user_id = {user_param} AND ubo.book_id = books_catalog.id
"""

_USER_BOOK_SELECT = """
SELECT user_books.id AS user_book_id,
       user_books.user_id,
       user_books.status,
       user_books.rating,
       user_books.rereads,
       user_books.notes,
       user_books.read_date,
       user_books.lent_to,
       user_books.lent_date,
       (
           SELECT json_group_array(
               json_object(
                   'id', s.id,
                   'user_id', s.user_id,
                   'name', s.name,
                   'slug', s.slug,
                   'color', s.color,
                   'created_at', s.created_at
               )
           )
           FROM (
               SELECT us.id, us.user_id, us.name, us.slug, us.color, us.created_at
               FROM user_book_shelves ubs
               JOIN user_shelves us ON us.id = ubs.shelf_id
               WHERE ubs.user_book_id = user_books.id
               ORDER BY us.name COLLATE NOCASE ASC, us.id ASC
           ) AS s
       ) AS shelves_json,
       books_catalog.isbn,
       books_catalog.title,
       books_catalog.authors,
       COALESCE(ubo.genres, books_catalog.genres) AS genres,
       COALESCE(ubo.publish_date, books_catalog.publish_date) AS publish_date,
       COALESCE(ubo.literary_form, works.literary_form) AS literary_form,
       COALESCE(ubo.format, books_catalog.format) AS format,
       COALESCE(ubo.page_count, books_catalog.page_count) AS page_count,
       COALESCE(ubo.duration_minutes, books_catalog.duration_minutes) AS duration_minutes,
       COALESCE(ubo.language, books_catalog.language) AS language,
       COALESCE(ubo.publisher, books_catalog.publisher) AS publisher,
       COALESCE(ubo.cover_url, books_catalog.cover_url) AS cover_url,
       books_catalog.source,
       books_catalog.created_by_user_id,
       works.external_key AS work_external_key,
       (ubo.id IS NOT NULL) AS has_user_override,
       (
           SELECT COUNT(*)
           FROM reading_sessions rs
           WHERE rs.user_book_id = user_books.id
       ) AS session_count,
       (
           SELECT COALESCE(SUM(rs.pages_read), 0)
           FROM reading_sessions rs
           WHERE rs.user_book_id = user_books.id
       ) AS total_pages_logged,
       (
           SELECT COALESCE(SUM(rs.duration_minutes), 0)
           FROM reading_sessions rs
           WHERE rs.user_book_id = user_books.id
       ) AS total_minutes_logged,
       (
           SELECT rs.current_page
           FROM reading_sessions rs
           WHERE rs.user_book_id = user_books.id AND rs.current_page IS NOT NULL
           ORDER BY rs.session_date DESC, rs.id DESC
           LIMIT 1
       ) AS latest_page,
       (
           SELECT rs.current_chapter
           FROM reading_sessions rs
           WHERE rs.user_book_id = user_books.id AND rs.current_chapter IS NOT NULL
           ORDER BY rs.session_date DESC, rs.id DESC
           LIMIT 1
       ) AS latest_chapter,
       (
           SELECT rs.session_date
           FROM reading_sessions rs
           WHERE rs.user_book_id = user_books.id
           ORDER BY rs.session_date DESC, rs.id DESC
           LIMIT 1
       ) AS last_session_date
FROM user_books
JOIN books_catalog ON books_catalog.id = user_books.book_id
LEFT JOIN works ON works.id = books_catalog.work_id
LEFT JOIN user_book_overrides ubo
       ON ubo.user_id = user_books.user_id AND ubo.book_id = books_catalog.id
"""

_READING_SESSION_SELECT = """
SELECT id,
       user_book_id,
       session_date,
       pages_read,
       current_page,
       duration_minutes,
       current_chapter,
       notes,
       created_at
FROM reading_sessions
"""

_READING_GOAL_SELECT = """
SELECT user_id,
       year,
       target_books,
       target_pages,
       target_listening_minutes,
       created_at,
       updated_at
FROM reading_goals
"""

_BOOK_QUOTE_SELECT = """
SELECT id,
       user_book_id,
       quote_text,
       page_number,
       chapter,
       note,
       created_at
FROM book_quotes
"""

_WORK_SELECT = """
SELECT id, external_key, match_key, canonical_title, authors, genres,
       first_publish_date, literary_form
FROM works
"""

_ANALYTICS_ENTRY_SELECT = """
SELECT user_books.id AS user_book_id,
       user_books.status,
       user_books.rating,
       user_books.rereads,
       user_books.read_date,
       books_catalog.work_id AS work_id,
       COALESCE(works.canonical_title, books_catalog.title) AS work_title,
       works.authors AS work_authors,
       books_catalog.authors AS book_authors,
       COALESCE(ubo.genres, works.genres) AS work_genres,
       COALESCE(ubo.genres, books_catalog.genres) AS book_genres,
       COALESCE(ubo.literary_form, works.literary_form) AS work_literary_form,
       COALESCE(ubo.format, books_catalog.format) AS book_format,
       COALESCE(ubo.page_count, books_catalog.page_count) AS page_count,
       COALESCE(ubo.duration_minutes, books_catalog.duration_minutes) AS duration_minutes,
       COALESCE(ubo.language, books_catalog.language) AS language
FROM user_books
JOIN books_catalog ON books_catalog.id = user_books.book_id
LEFT JOIN works ON works.id = books_catalog.work_id
LEFT JOIN user_book_overrides ubo
       ON ubo.user_id = user_books.user_id AND ubo.book_id = books_catalog.id
"""

_EDITION_OVERRIDE_SELECT = """
SELECT user_id,
       book_id,
       format,
       language,
       page_count,
       duration_minutes,
       publisher,
       publish_date,
       cover_url,
       literary_form,
       genres,
       updated_at
FROM user_book_overrides
"""

_ANALYTICS_SESSION_SELECT = """
SELECT reading_sessions.id AS session_id,
       reading_sessions.user_book_id,
       reading_sessions.session_date,
       reading_sessions.pages_read,
       reading_sessions.current_page,
       reading_sessions.duration_minutes,
       reading_sessions.current_chapter
FROM reading_sessions
JOIN user_books ON user_books.id = reading_sessions.user_book_id
"""

_USER_SELECT = """
SELECT id,
       email,
       username,
       display_name,
       password_hash,
       role,
       tier,
       token_version,
       created_at
FROM users
"""

_OAUTH_ACCOUNT_SELECT = """
SELECT provider,
       provider_user_id,
       provider_email,
       created_at
FROM user_oauth_accounts
"""


def _decode_authors(value: str | list[object]) -> list[str | None]:
    authors = json.loads(value) if isinstance(value, str) else value
    if not isinstance(authors, list) or any(
        author is not None and not isinstance(author, str) for author in authors
    ):
        raise ValueError("Invalid authors data stored in the book catalog.")
    return cast(list[str | None], authors)


def _decode_genres(value: str | list[object] | None) -> list[str] | None:
    if value is None:
        return None

    genres = json.loads(value) if isinstance(value, str) else value
    if not isinstance(genres, list) or any(not isinstance(genre, str) for genre in genres):
        raise ValueError("Invalid genres data stored in the book catalog.")
    return cast(list[str], genres)


def _row_get(row: sqlite3.Row | Mapping[str, Any], key: str, default: Any = None) -> Any:
    if isinstance(row, sqlite3.Row):
        return row[key] if key in row.keys() else default
    return row.get(key, default)


def _book_from_row(row: sqlite3.Row | Mapping[str, Any]) -> Book:
    return Book(
        isbn=row["isbn"],
        title=row["title"],
        authors=_decode_authors(row["authors"]),
        genres=_decode_genres(row["genres"]),
        publish_date=row["publish_date"],
        work_id=row["work_external_key"],
        cover_url=row["cover_url"],
        literary_form=_row_get(row, "literary_form"),
        format=row["format"],
        language=row["language"],
        publisher=row["publisher"],
        page_count=_row_get(row, "page_count"),
        duration_minutes=_row_get(row, "duration_minutes"),
        source=cast(CatalogSource, _row_get(row, "source", "manual") or "manual"),
        created_by_user_id=_row_get(row, "created_by_user_id"),
    )


def _work_from_row(row: sqlite3.Row | Mapping[str, Any], *, id_column: str = "id") -> Work:
    raw_authors = _decode_authors(row["authors"])
    authors = [author for author in raw_authors if isinstance(author, str) and author]
    genres = _decode_genres(row["genres"]) or []
    return Work(
        id=int(row[id_column]),
        canonical_title=row["canonical_title"],
        authors=authors,
        genres=genres,
        first_publish_date=row["first_publish_date"],
        external_key=row["external_key"],
        match_key=row["match_key"],
        literary_form=_row_get(row, "literary_form"),
    )


def _decode_shelves(value: object) -> list[Shelf]:
    if value is None:
        return []
    raw_items = json.loads(value) if isinstance(value, str) else value
    if not isinstance(raw_items, list):
        return []
    result: list[Shelf] = []
    for item in raw_items:
        if not isinstance(item, Mapping):
            continue
        raw_id = item.get("id")
        raw_name = item.get("name")
        raw_slug = item.get("slug")
        raw_user_id = item.get("user_id")
        if raw_id is None or not isinstance(raw_name, str) or not isinstance(raw_slug, str):
            continue
        raw_color = item.get("color")
        raw_created_at = item.get("created_at")
        created_at = (
            raw_created_at.isoformat()
            if hasattr(raw_created_at, "isoformat")
            else (str(raw_created_at) if raw_created_at is not None else None)
        )
        result.append(
            Shelf(
                id=int(raw_id),
                user_id=str(raw_user_id or ""),
                name=raw_name,
                slug=raw_slug,
                color=cast(ShelfColor | None, raw_color),
                book_count=0,
                created_at=created_at,
            )
        )
    return result


def _shelf_from_row(row: sqlite3.Row | Mapping[str, Any]) -> Shelf:
    raw_created_at = _row_get(row, "created_at")
    created_at = (
        raw_created_at.isoformat()
        if hasattr(raw_created_at, "isoformat")
        else (str(raw_created_at) if raw_created_at is not None else None)
    )
    raw_count = _row_get(row, "book_count")
    return Shelf(
        id=int(row["id"]),
        user_id=str(row["user_id"]),
        name=str(row["name"]),
        slug=str(row["slug"]),
        color=cast(ShelfColor | None, _row_get(row, "color")),
        book_count=int(raw_count) if raw_count is not None else 0,
        created_at=created_at,
    )


def _book_quote_from_row(row: sqlite3.Row | Mapping[str, Any]) -> BookQuote:
    raw_page = _row_get(row, "page_number")
    raw_created_at = _row_get(row, "created_at")
    created_at = (
        raw_created_at.isoformat()
        if hasattr(raw_created_at, "isoformat")
        else (str(raw_created_at) if raw_created_at is not None else None)
    )
    return BookQuote(
        id=int(row["id"]),
        user_book_id=int(row["user_book_id"]),
        quote_text=str(row["quote_text"]),
        page_number=int(raw_page) if raw_page is not None else None,
        chapter=_row_get(row, "chapter"),
        note=_row_get(row, "note"),
        created_at=created_at,
    )


def _user_book_from_row(row: sqlite3.Row | Mapping[str, Any]) -> UserBook:
    book = _book_from_row(row)
    raw_session_count = _row_get(row, "session_count")
    session_count = int(raw_session_count) if raw_session_count is not None else 0
    progress: ReadingProgress | None = None
    if session_count > 0:
        raw_latest_page = _row_get(row, "latest_page")
        raw_total_pages = _row_get(row, "total_pages_logged")
        raw_total_minutes = _row_get(row, "total_minutes_logged")
        progress = compute_reading_progress(
            session_count=session_count,
            latest_page=int(raw_latest_page) if raw_latest_page is not None else None,
            latest_chapter=_row_get(row, "latest_chapter"),
            total_pages_logged=int(raw_total_pages) if raw_total_pages is not None else 0,
            total_minutes_logged=int(raw_total_minutes) if raw_total_minutes is not None else 0,
            last_session_date=_row_get(row, "last_session_date"),
            book_format=book.format,
            page_count=book.page_count,
            duration_minutes=book.duration_minutes,
        )

    return UserBook(
        id=int(row["user_book_id"]),
        user_id=row["user_id"],
        book=book,
        status=validate_reading_status(row["status"]),
        rating=validate_rating(row["rating"]),
        rereads=validate_rereads(row["rereads"]),
        notes=row["notes"],
        read_date=row["read_date"],
        lent_to=_row_get(row, "lent_to"),
        lent_date=_row_get(row, "lent_date"),
        shelves=_decode_shelves(_row_get(row, "shelves_json")),
        progress=progress,
        has_user_override=bool(_row_get(row, "has_user_override", False)),
    )


def _edition_override_from_row(row: sqlite3.Row | Mapping[str, Any]) -> EditionOverride:
    raw_genres = _decode_genres(_row_get(row, "genres"))
    raw_pages = _row_get(row, "page_count")
    raw_duration = _row_get(row, "duration_minutes")
    raw_updated = _row_get(row, "updated_at")
    updated_at = (
        raw_updated.isoformat()
        if hasattr(raw_updated, "isoformat")
        else (str(raw_updated) if raw_updated is not None else None)
    )
    return EditionOverride(
        user_id=str(row["user_id"]),
        book_id=int(row["book_id"]),
        format=_row_get(row, "format"),
        language=_row_get(row, "language"),
        page_count=int(raw_pages) if raw_pages is not None else None,
        duration_minutes=int(raw_duration) if raw_duration is not None else None,
        publisher=_row_get(row, "publisher"),
        publish_date=_row_get(row, "publish_date"),
        cover_url=_row_get(row, "cover_url"),
        literary_form=_row_get(row, "literary_form"),
        genres=tuple(raw_genres) if raw_genres is not None else None,
        updated_at=updated_at,
    )


_OVERRIDE_COLUMNS: tuple[str, ...] = (
    "format",
    "language",
    "page_count",
    "duration_minutes",
    "publisher",
    "publish_date",
    "cover_url",
    "literary_form",
    "genres",
)


def _build_merged_override_fields(
    *,
    existing_override: sqlite3.Row | Mapping[str, Any] | None,
    base_row: sqlite3.Row | Mapping[str, Any],
    catalog_updates: dict[str, Any],
    work_literary_form: LiteraryForm | None | _UnsetType,
) -> tuple[dict[str, Any], bool]:
    merged: dict[str, Any] = {}
    for col in _OVERRIDE_COLUMNS:
        existing_val = _row_get(existing_override, col) if existing_override is not None else None
        if col == "genres":
            current_val: Any = _decode_genres(existing_val)
        else:
            current_val = existing_val

        has_submitted = (
            col == "literary_form" and not isinstance(work_literary_form, _UnsetType)
        ) or col in catalog_updates
        if not has_submitted:
            merged[col] = current_val
            continue

        submitted = work_literary_form if col == "literary_form" else catalog_updates[col]
        base_raw = _row_get(base_row, col)
        if col == "genres":
            base_val: Any = _decode_genres(base_raw)
            same_as_base = submitted is not None and set(submitted) == set(base_val or [])
        else:
            base_val = base_raw
            same_as_base = submitted == base_val

        if submitted is None or same_as_base:
            merged[col] = None
        else:
            merged[col] = submitted

    has_any = any(merged[col] is not None for col in _OVERRIDE_COLUMNS)
    return merged, has_any


def _reading_session_from_row(row: sqlite3.Row | Mapping[str, Any]) -> ReadingSession:
    raw_pages = _row_get(row, "pages_read")
    raw_current_page = _row_get(row, "current_page")
    raw_duration = _row_get(row, "duration_minutes")
    raw_created_at = _row_get(row, "created_at")
    created_at = (
        raw_created_at.isoformat()
        if hasattr(raw_created_at, "isoformat")
        else (str(raw_created_at) if raw_created_at is not None else None)
    )
    return ReadingSession(
        id=int(row["id"]),
        user_book_id=int(row["user_book_id"]),
        session_date=str(row["session_date"]),
        pages_read=int(raw_pages) if raw_pages is not None else None,
        current_page=int(raw_current_page) if raw_current_page is not None else None,
        duration_minutes=int(raw_duration) if raw_duration is not None else None,
        current_chapter=_row_get(row, "current_chapter"),
        notes=_row_get(row, "notes"),
        created_at=created_at,
    )


def _reading_goal_from_row(row: sqlite3.Row | Mapping[str, Any]) -> ReadingGoal:
    raw_books = _row_get(row, "target_books")
    raw_pages = _row_get(row, "target_pages")
    raw_listening = _row_get(row, "target_listening_minutes")
    raw_created_at = _row_get(row, "created_at")
    raw_updated_at = _row_get(row, "updated_at")
    created_at = (
        raw_created_at.isoformat()
        if hasattr(raw_created_at, "isoformat")
        else (str(raw_created_at) if raw_created_at is not None else None)
    )
    updated_at = (
        raw_updated_at.isoformat()
        if hasattr(raw_updated_at, "isoformat")
        else (str(raw_updated_at) if raw_updated_at is not None else None)
    )
    return ReadingGoal(
        user_id=str(row["user_id"]),
        year=int(row["year"]),
        target_books=int(raw_books) if raw_books is not None else None,
        target_pages=int(raw_pages) if raw_pages is not None else None,
        target_listening_minutes=int(raw_listening) if raw_listening is not None else None,
        created_at=created_at,
        updated_at=updated_at,
    )


def _analytics_entry_from_row(row: sqlite3.Row | Mapping[str, Any]) -> AnalyticsEntry:
    raw_work_authors = _row_get(row, "work_authors")
    decoded_work_authors = (
        [a for a in _decode_authors(raw_work_authors) if isinstance(a, str) and a]
        if raw_work_authors is not None
        else []
    )
    if not decoded_work_authors:
        raw_book_authors = _row_get(row, "book_authors")
        decoded_work_authors = (
            [a for a in _decode_authors(raw_book_authors) if isinstance(a, str) and a]
            if raw_book_authors is not None
            else []
        )

    raw_work_genres = _row_get(row, "work_genres")
    decoded_work_genres = _decode_genres(raw_work_genres) or []
    if not decoded_work_genres:
        raw_book_genres = _row_get(row, "book_genres")
        decoded_work_genres = _decode_genres(raw_book_genres) or []

    raw_work_id = _row_get(row, "work_id")
    work_id = int(raw_work_id) if raw_work_id is not None else None
    raw_pages = _row_get(row, "page_count")
    raw_duration = _row_get(row, "duration_minutes")

    return AnalyticsEntry(
        record_id=int(row["user_book_id"]),
        status=validate_reading_status(row["status"]),
        rating=validate_rating(row["rating"]),
        rereads=validate_rereads(row["rereads"]),
        read_date=row["read_date"],
        work_id=work_id,
        work_title=str(_row_get(row, "work_title") or ""),
        work_authors=decoded_work_authors,
        work_genres=decoded_work_genres,
        work_literary_form=_row_get(row, "work_literary_form"),
        book_format=_row_get(row, "book_format"),
        page_count=int(raw_pages) if raw_pages is not None else None,
        duration_minutes=int(raw_duration) if raw_duration is not None else None,
        language=_row_get(row, "language"),
    )


def _analytics_session_from_row(row: sqlite3.Row | Mapping[str, Any]) -> AnalyticsSession:
    raw_pages = _row_get(row, "pages_read")
    raw_current_page = _row_get(row, "current_page")
    raw_duration = _row_get(row, "duration_minutes")
    return AnalyticsSession(
        session_id=int(row["session_id"]),
        user_book_id=int(row["user_book_id"]),
        session_date=str(row["session_date"]),
        pages_read=int(raw_pages) if raw_pages is not None else None,
        current_page=int(raw_current_page) if raw_current_page is not None else None,
        duration_minutes=int(raw_duration) if raw_duration is not None else None,
        current_chapter=_row_get(row, "current_chapter"),
    )


def _format_timestamp(value: Any) -> str | None:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return str(value.isoformat())
    return str(value)


def _oauth_account_from_row(row: sqlite3.Row | Mapping[str, Any]) -> OAuthAccount:
    return OAuthAccount(
        provider=validate_oauth_provider(str(row["provider"])),
        provider_user_id=str(row["provider_user_id"]),
        provider_email=_row_get(row, "provider_email"),
        created_at=_format_timestamp(_row_get(row, "created_at")),
    )


def _user_from_row(
    row: sqlite3.Row | Mapping[str, Any],
    oauth_rows: Sequence[sqlite3.Row | Mapping[str, Any]] = (),
) -> User:
    raw_role = _row_get(row, "role") or "user"
    raw_tier = _row_get(row, "tier") or "self_hosted"
    raw_token_version = _row_get(row, "token_version")
    token_version = int(raw_token_version) if raw_token_version is not None else 1
    return User(
        id=str(row["id"]),
        email=_row_get(row, "email"),
        username=_row_get(row, "username"),
        display_name=_row_get(row, "display_name"),
        role=validate_user_role(str(raw_role)),
        tier=validate_user_tier(str(raw_tier)),
        created_at=_format_timestamp(_row_get(row, "created_at")),
        oauth_accounts=tuple(_oauth_account_from_row(acc) for acc in oauth_rows),
        has_password=bool(_row_get(row, "password_hash")),
        token_version=token_version,
    )


def _validate_provider_user_id(provider_user_id: str) -> str:
    if not isinstance(provider_user_id, str) or not provider_user_id.strip():
        raise ValueError("OAuth provider_user_id must be a non-empty string.")
    return provider_user_id.strip()


def _validate_book_fields(
    book: Book,
) -> tuple[
    str | None,
    LiteraryForm | None,
    BookFormat | None,
    int | None,
    int | None,
    str | None,
    str | None,
    str | None,
    CatalogSource,
    str | None,
]:
    try:
        canonical_isbn = validate_optional_isbn(book.isbn)
    except ValueError as exc:
        raise ValueError("Cannot save a book with an invalid ISBN.") from exc

    literary_form = validate_literary_form(book.literary_form)
    book_format = validate_book_format(book.format)
    page_count = validate_page_count(book.page_count)
    duration_minutes = validate_duration_minutes(book.duration_minutes)
    language = normalize_language(book.language)
    publisher = normalize_publisher(book.publisher)
    cover_url = validate_cover_url(book.cover_url)
    source = validate_catalog_source(book.source)
    if book.created_by_user_id is None:
        created_by_user_id = None
    elif isinstance(book.created_by_user_id, str):
        created_by_user_id = book.created_by_user_id.strip() or None
    else:
        raise ValueError("created_by_user_id must be a string or None.")

    return (
        canonical_isbn,
        literary_form,
        book_format,
        page_count,
        duration_minutes,
        language,
        publisher,
        cover_url,
        source,
        created_by_user_id,
    )


def _earliest_publish_date(first: str | None, second: str | None) -> str | None:
    if first is None:
        return second
    if second is None:
        return first
    if first[:4] != second[:4]:
        return first if first[:4] < second[:4] else second
    if first.startswith(second) or second.startswith(first):
        return first if len(first) >= len(second) else second
    return min(first, second)


def _merge_genres(
    existing: list[str] | None,
    incoming: list[str] | None,
    *,
    preserve_explicit_broad: bool = False,
) -> list[str]:
    combined = [genre for genre in (existing or []) if genre] + [
        genre for genre in (incoming or []) if genre
    ]
    return normalize_genres(combined, preserve_explicit_broad=preserve_explicit_broad) or []


def _validate_user_id(user_id: str) -> str:
    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("user_id must not be empty.")
    return user_id.strip()


def _validate_user_book_fields(
    user_id: str,
    status: str,
    rating: int | None,
    rereads: int,
    notes: str | None,
    read_date: str | None,
    lent_to: str | None = None,
    lent_date: str | None = None,
) -> tuple[str, ReadingStatus, int | None, int, str | None, str | None, str | None, str | None]:
    clean_user_id = _validate_user_id(user_id)
    validated_status = validate_reading_status(status)
    validated_rating = validate_rating(rating)
    validated_rereads = validate_rereads(rereads)
    clean_notes = validate_notes(notes)
    validated_read_date = validate_read_date(read_date)
    clean_lent_to = validate_lent_to(lent_to)
    clean_lent_date = validate_lent_date(lent_date) if clean_lent_to is not None else None
    return (
        clean_user_id,
        validated_status,
        validated_rating,
        validated_rereads,
        clean_notes,
        validated_read_date,
        clean_lent_to,
        clean_lent_date,
    )


def _validate_user_book_patch_fields(
    user_id: str,
    *,
    status: str | _UnsetType = UNSET,
    rating: int | None | _UnsetType = UNSET,
    rereads: int | _UnsetType = UNSET,
    notes: str | None | _UnsetType = UNSET,
    read_date: str | None | _UnsetType = UNSET,
    lent_to: str | None | _UnsetType = UNSET,
    lent_date: str | None | _UnsetType = UNSET,
) -> tuple[str, dict[str, Any]]:
    clean_user_id = _validate_user_id(user_id)
    updates: dict[str, Any] = {}
    if not isinstance(status, _UnsetType):
        updates["status"] = validate_reading_status(status)
    if not isinstance(rating, _UnsetType):
        updates["rating"] = validate_rating(rating)
    if not isinstance(rereads, _UnsetType):
        updates["rereads"] = validate_rereads(rereads)
    if not isinstance(notes, _UnsetType):
        updates["notes"] = validate_notes(notes)
    if not isinstance(read_date, _UnsetType):
        updates["read_date"] = validate_read_date(read_date)
    if not isinstance(lent_to, _UnsetType):
        clean_lent_to = validate_lent_to(lent_to)
        updates["lent_to"] = clean_lent_to
        if clean_lent_to is None:
            updates["lent_date"] = None
    if not isinstance(lent_date, _UnsetType):
        if "lent_to" in updates and updates["lent_to"] is None:
            updates["lent_date"] = None
        else:
            updates["lent_date"] = validate_lent_date(lent_date)
    return clean_user_id, updates


def _validate_edition_cover_url(value: str | None) -> str | None:
    return validate_cover_url(value)


def _validate_book_edition_patch_fields(
    user_id: str,
    *,
    book_format: str | None | _UnsetType = UNSET,
    language: str | None | _UnsetType = UNSET,
    page_count: int | None | _UnsetType = UNSET,
    duration_minutes: int | None | _UnsetType = UNSET,
    publisher: str | None | _UnsetType = UNSET,
    publish_date: str | None | _UnsetType = UNSET,
    cover_url: str | None | _UnsetType = UNSET,
    literary_form: str | None | _UnsetType = UNSET,
    genres: list[str] | None | _UnsetType = UNSET,
) -> tuple[str, dict[str, Any], LiteraryForm | None | _UnsetType, bool]:
    clean_user_id = _validate_user_id(user_id)
    catalog_updates: dict[str, Any] = {}
    work_literary_form: LiteraryForm | None | _UnsetType = UNSET
    genres_changed = False

    if not isinstance(book_format, _UnsetType):
        catalog_updates["format"] = validate_book_format(book_format)
    if not isinstance(language, _UnsetType):
        if language is not None and not isinstance(language, str):
            raise ValueError("language must be a string or None.")
        catalog_updates["language"] = normalize_language(language)
    if not isinstance(page_count, _UnsetType):
        catalog_updates["page_count"] = validate_page_count(page_count)
    if not isinstance(duration_minutes, _UnsetType):
        catalog_updates["duration_minutes"] = validate_duration_minutes(duration_minutes)
    if not isinstance(publisher, _UnsetType):
        if publisher is not None and not isinstance(publisher, str):
            raise ValueError("publisher must be a string or None.")
        catalog_updates["publisher"] = normalize_publisher(publisher)
    if not isinstance(publish_date, _UnsetType):
        if publish_date is not None and not isinstance(publish_date, str):
            raise ValueError("publish_date must be a string or None.")
        catalog_updates["publish_date"] = normalize_publish_date(publish_date)
    if not isinstance(cover_url, _UnsetType):
        catalog_updates["cover_url"] = _validate_edition_cover_url(cover_url)
    if not isinstance(literary_form, _UnsetType):
        work_literary_form = validate_literary_form(literary_form)
    if not isinstance(genres, _UnsetType):
        if genres is None:
            normalized_genres = None
        elif isinstance(genres, list) and all(isinstance(g, str) for g in genres):
            normalized_genres = normalize_genres(genres, preserve_explicit_broad=True)
        else:
            raise ValueError("genres must be a list of strings or None.")
        catalog_updates["genres"] = normalized_genres
        genres_changed = True

    return clean_user_id, catalog_updates, work_literary_form, genres_changed


class SQLiteBookRepository:
    def __init__(
        self,
        database_path: str | Path = DEFAULT_DATABASE_PATH,
        *,
        check_same_thread: bool = True,
    ) -> None:
        self.database_path = str(database_path)
        if self.database_path != ":memory:":
            Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)

        self._connection = sqlite3.connect(
            self.database_path,
            check_same_thread=check_same_thread,
        )
        try:
            self._connection.row_factory = sqlite3.Row
            self._connection.execute("PRAGMA foreign_keys = ON")
            self._connection.execute("PRAGMA busy_timeout = 5000")
            version_row = self._connection.execute("PRAGMA user_version").fetchone()
            schema_version = int(version_row[0]) if version_row is not None else 0
            if self.database_path == ":memory:" or schema_version < _SQLITE_SCHEMA_VERSION:
                if self.database_path != ":memory:":
                    self._connection.execute("PRAGMA journal_mode = WAL")
                self._connection.executescript(_SCHEMA)
                self._migrate_schema_and_backfill()
                if self.database_path != ":memory:":
                    self._connection.execute(f"PRAGMA user_version = {_SQLITE_SCHEMA_VERSION}")
        except Exception:
            self._connection.close()
            raise

    def _ensure_user(self, user_id: str) -> str:
        clean_user_id = _validate_user_id(user_id)
        self._connection.execute(
            """
            INSERT INTO users (id, tier)
            VALUES (?, 'self_hosted')
            ON CONFLICT(id) DO NOTHING
            """,
            (clean_user_id,),
        )
        return clean_user_id

    def _migrate_schema_and_backfill(self) -> None:
        users_columns = {
            row["name"] for row in self._connection.execute("PRAGMA table_info(users)").fetchall()
        }
        if (
            "username" not in users_columns
            or "display_name" not in users_columns
            or "role" not in users_columns
            or "token_version" not in users_columns
        ):
            with self._connection:
                if "username" not in users_columns:
                    self._connection.execute("ALTER TABLE users ADD COLUMN username TEXT")
                if "display_name" not in users_columns:
                    self._connection.execute("ALTER TABLE users ADD COLUMN display_name TEXT")
                if "role" not in users_columns:
                    self._connection.execute(
                        "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'user' "
                        f"CHECK (role IN ({_USER_ROLE_SQL_VALUES}))"
                    )
                if "token_version" not in users_columns:
                    self._connection.execute(
                        "ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 1 "
                        "CHECK (token_version >= 1)"
                    )
        with self._connection:
            self._connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_lower "
                "ON users(LOWER(username)) WHERE username IS NOT NULL"
            )

        works_columns = {
            row["name"] for row in self._connection.execute("PRAGMA table_info(works)").fetchall()
        }
        if "literary_form" not in works_columns:
            with self._connection:
                self._connection.execute(
                    "ALTER TABLE works ADD COLUMN literary_form TEXT CHECK ("
                    f"literary_form IS NULL OR literary_form IN ({_LITERARY_FORM_SQL_VALUES})"
                    ")"
                )

        books_info = {
            row["name"]: row
            for row in self._connection.execute("PRAGMA table_info(books_catalog)").fetchall()
        }
        books_ddl_row = self._connection.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'books_catalog'"
        ).fetchone()
        books_ddl = str(books_ddl_row["sql"]) if books_ddl_row and books_ddl_row["sql"] else ""
        books_fks = self._connection.execute("PRAGMA foreign_key_list(books_catalog)").fetchall()

        user_books_ddl_row = self._connection.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'user_books'"
        ).fetchone()
        user_books_ddl = (
            str(user_books_ddl_row["sql"])
            if user_books_ddl_row and user_books_ddl_row["sql"]
            else ""
        )
        user_books_fks = self._connection.execute("PRAGMA foreign_key_list(user_books)").fetchall()

        with self._connection:
            existing_user_ids = {
                str(row["user_id"]).strip()
                for row in self._connection.execute(
                    "SELECT DISTINCT user_id FROM user_books"
                ).fetchall()
                if isinstance(row["user_id"], str) and row["user_id"].strip()
            }
            if "created_by_user_id" in books_info:
                existing_user_ids.update(
                    str(row["created_by_user_id"]).strip()
                    for row in self._connection.execute(
                        "SELECT DISTINCT created_by_user_id FROM books_catalog "
                        "WHERE created_by_user_id IS NOT NULL"
                    ).fetchall()
                    if isinstance(row["created_by_user_id"], str)
                    and row["created_by_user_id"].strip()
                )
            for uid in sorted(existing_user_ids):
                self._ensure_user(uid)

        required_book_columns = {
            "work_id",
            "format",
            "page_count",
            "duration_minutes",
            "language",
            "publisher",
            "source",
            "created_by_user_id",
        }
        has_created_by_fk = any(
            fk["from"] == "created_by_user_id"
            and fk["table"] == "users"
            and str(fk["on_delete"]).upper() == "SET NULL"
            for fk in books_fks
        )
        needs_books_recreate = (
            int(books_info["isbn"]["notnull"]) != 0
            or "literary_form" in books_info
            or not required_book_columns.issubset(books_info)
            or "'Paperback'" in books_ddl
            or "LENGTH(TRIM(isbn)) > 0" not in books_ddl
            or not has_created_by_fk
        )

        has_book_restrict_fk = any(
            fk["from"] == "book_id"
            and fk["table"] == "books_catalog"
            and str(fk["on_delete"]).upper() == "RESTRICT"
            for fk in user_books_fks
        )
        has_user_cascade_fk = any(
            fk["from"] == "user_id"
            and fk["table"] == "users"
            and str(fk["on_delete"]).upper() == "CASCADE"
            for fk in user_books_fks
        )
        user_books_ddl_upper = user_books_ddl.upper()
        has_10_point_rating_check = "BETWEEN 0 AND 10" in user_books_ddl_upper
        rescale_legacy_ratings = (
            "BETWEEN 1 AND 5" in user_books_ddl_upper and not has_10_point_rating_check
        )
        needs_user_books_recreate = not (
            has_book_restrict_fk and has_user_cascade_fk and has_10_point_rating_check
        )

        legacy_literary_forms: dict[int, LiteraryForm] = {}
        if "literary_form" in books_info:
            for row in self._connection.execute(
                "SELECT id, literary_form FROM books_catalog WHERE literary_form IS NOT NULL"
            ).fetchall():
                normalized_form = normalize_literary_form(row["literary_form"])
                if normalized_form is not None:
                    legacy_literary_forms[int(row["id"])] = normalized_form

        if needs_books_recreate or needs_user_books_recreate:
            if self._connection.in_transaction:
                self._connection.commit()
            self._connection.execute("PRAGMA foreign_keys = OFF")
            previous_isolation = self._connection.isolation_level
            self._connection.isolation_level = None
            try:
                self._connection.execute("BEGIN IMMEDIATE")
                if needs_books_recreate:
                    self._recreate_books_catalog_table(books_info)
                if needs_user_books_recreate:
                    self._recreate_user_books_table(rescale_legacy_ratings=rescale_legacy_ratings)
                self._connection.execute("COMMIT")
            except Exception:
                if self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise
            finally:
                self._connection.isolation_level = previous_isolation
                self._connection.execute("PRAGMA foreign_keys = ON")

            fk_violations = self._connection.execute("PRAGMA foreign_key_check").fetchall()
            if fk_violations:
                raise sqlite3.IntegrityError(
                    f"Foreign key violations detected after migration: {fk_violations}"
                )

        with self._connection:
            user_books_columns = {
                row["name"]
                for row in self._connection.execute("PRAGMA table_info(user_books)").fetchall()
            }
            if "lent_to" not in user_books_columns:
                self._connection.execute("ALTER TABLE user_books ADD COLUMN lent_to TEXT")
            if "lent_date" not in user_books_columns:
                self._connection.execute("ALTER TABLE user_books ADD COLUMN lent_date TEXT")
            self._connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_user_books_lent_to "
                "ON user_books(user_id) WHERE lent_to IS NOT NULL"
            )
            self._connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_books_catalog_work_id ON books_catalog(work_id)"
            )
            self._connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_books_catalog_created_by_user_id "
                "ON books_catalog(created_by_user_id)"
            )
            self._connection.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_user_books_user_book "
                "ON user_books(user_id, book_id)"
            )

            unlinked_rows = self._connection.execute(
                "SELECT id, title, authors, genres, publish_date "
                "FROM books_catalog WHERE work_id IS NULL ORDER BY id ASC"
            ).fetchall()
            for row in unlinked_rows:
                row_id = int(row["id"])
                work_db_id = self._resolve_or_create_work(
                    title=row["title"],
                    authors=_decode_authors(row["authors"]),
                    genres=_decode_genres(row["genres"]),
                    publish_date=row["publish_date"],
                    external_key=None,
                    literary_form=legacy_literary_forms.get(row_id),
                )
                self._connection.execute(
                    "UPDATE books_catalog SET work_id = ? WHERE id = ?",
                    (work_db_id, row_id),
                )

            for book_id, form in legacy_literary_forms.items():
                work_row = self._connection.execute(
                    "SELECT work_id FROM books_catalog WHERE id = ?",
                    (book_id,),
                ).fetchone()
                if work_row is not None and work_row["work_id"] is not None:
                    self._connection.execute(
                        "UPDATE works SET literary_form = ? WHERE id = ? AND literary_form IS NULL",
                        (form, int(work_row["work_id"])),
                    )

    def _recreate_books_catalog_table(self, existing_columns: Mapping[str, sqlite3.Row]) -> None:
        self._connection.execute("DROP TRIGGER IF EXISTS books_catalog_ai")
        self._connection.execute("DROP TRIGGER IF EXISTS books_catalog_ad")
        self._connection.execute("DROP TRIGGER IF EXISTS books_catalog_au")
        self._connection.execute("DROP TABLE IF EXISTS books_catalog_new")
        self._connection.execute(_BOOKS_CATALOG_TABLE_DDL.format(table_name="books_catalog_new"))

        rows = self._connection.execute("SELECT * FROM books_catalog ORDER BY id ASC").fetchall()
        for row in rows:
            raw_isbn = row["isbn"]
            clean_row_isbn = raw_isbn.strip() or None if isinstance(raw_isbn, str) else None
            work_id = row["work_id"] if "work_id" in existing_columns else None
            raw_format = row["format"] if "format" in existing_columns else None
            normalized_format = normalize_book_format(raw_format)
            raw_pages = row["page_count"] if "page_count" in existing_columns else None
            page_count = (
                raw_pages
                if isinstance(raw_pages, int) and not isinstance(raw_pages, bool) and raw_pages > 0
                else None
            )
            raw_duration = (
                row["duration_minutes"] if "duration_minutes" in existing_columns else None
            )
            duration_minutes = (
                raw_duration
                if isinstance(raw_duration, int)
                and not isinstance(raw_duration, bool)
                and raw_duration > 0
                else None
            )
            language = row["language"] if "language" in existing_columns else None
            publisher = row["publisher"] if "publisher" in existing_columns else None
            raw_source = row["source"] if "source" in existing_columns else "manual"
            try:
                source = validate_catalog_source(raw_source) if raw_source is not None else "manual"
            except ValueError:
                source = "manual"
            raw_creator = (
                row["created_by_user_id"] if "created_by_user_id" in existing_columns else None
            )
            created_by_user_id = (
                raw_creator.strip() or None if isinstance(raw_creator, str) else None
            )

            self._connection.execute(
                """
                INSERT INTO books_catalog_new (
                    id, isbn, work_id, title, authors, genres, publish_date,
                    format, page_count, duration_minutes, language, publisher,
                    cover_url, source, created_by_user_id, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(row["id"]),
                    clean_row_isbn,
                    work_id,
                    row["title"],
                    row["authors"],
                    row["genres"],
                    row["publish_date"],
                    normalized_format,
                    page_count,
                    duration_minutes,
                    language,
                    publisher,
                    row["cover_url"],
                    source,
                    created_by_user_id,
                    row["created_at"],
                ),
            )

        self._connection.execute("DROP TABLE books_catalog")
        self._connection.execute("ALTER TABLE books_catalog_new RENAME TO books_catalog")
        self._connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_books_catalog_work_id ON books_catalog(work_id)"
        )
        self._connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_books_catalog_created_by_user_id "
            "ON books_catalog(created_by_user_id)"
        )
        for statement in _FTS_TRIGGERS_SQL.strip().split("END;"):
            stmt = statement.strip()
            if stmt:
                self._connection.execute(f"{stmt} END;")
        self._connection.execute(
            "INSERT INTO books_catalog_fts(books_catalog_fts) VALUES('rebuild')"
        )

    def _recreate_user_books_table(self, *, rescale_legacy_ratings: bool = False) -> None:
        existing_cols = {
            row["name"]
            for row in self._connection.execute("PRAGMA table_info(user_books)").fetchall()
        }
        lent_to_expr = "lent_to" if "lent_to" in existing_cols else "NULL"
        lent_date_expr = "lent_date" if "lent_date" in existing_cols else "NULL"
        self._connection.execute("DROP TABLE IF EXISTS user_books_new")
        self._connection.execute(_USER_BOOKS_TABLE_DDL.format(table_name="user_books_new"))
        rating_select = (
            "CASE WHEN rating IS NOT NULL THEN rating * 2 ELSE NULL END"
            if rescale_legacy_ratings
            else "rating"
        )
        self._connection.execute(
            f"""
            INSERT INTO user_books_new (
                id, user_id, book_id, status, rating, rereads, notes, read_date,
                lent_to, lent_date
            )
            SELECT id,
                   TRIM(user_id),
                   book_id,
                   COALESCE(NULLIF(TRIM(status), ''), 'to_read'),
                   {rating_select},
                   rereads,
                   notes,
                   read_date,
                   {lent_to_expr},
                   {lent_date_expr}
            FROM user_books
            ORDER BY id ASC
            """
        )
        self._connection.execute("DROP TABLE user_books")
        self._connection.execute("ALTER TABLE user_books_new RENAME TO user_books")
        self._connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_user_books_user_book "
            "ON user_books(user_id, book_id)"
        )
        self._connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_user_books_user_id ON user_books(user_id)"
        )
        self._connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_user_books_book_id ON user_books(book_id)"
        )
        self._connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_user_books_rating ON user_books(rating)"
        )

    def _enrich_work_row(
        self,
        row: sqlite3.Row,
        *,
        authors: list[str] | None = None,
        genres: list[str] | None = None,
        publish_date: str | None = None,
        external_key: str | None = None,
        match_key: str = "",
        literary_form: LiteraryForm | None = None,
        preserve_explicit_broad: bool = False,
    ) -> None:
        existing_authors = normalize_authors(_decode_authors(row["authors"]))
        merged_authors = normalize_authors(existing_authors + (authors or []))
        updated_authors = merged_authors if merged_authors else existing_authors
        updated_genres = _merge_genres(
            _decode_genres(row["genres"]),
            genres,
            preserve_explicit_broad=preserve_explicit_broad,
        )
        updated_date = _earliest_publish_date(
            normalize_publish_date(row["first_publish_date"]),
            normalize_publish_date(publish_date),
        )
        updated_external_key = row["external_key"] or normalize_work_key(external_key)
        updated_match_key = row["match_key"] or match_key
        updated_literary_form = _row_get(row, "literary_form") or literary_form

        self._connection.execute(
            """
            UPDATE works
            SET external_key = ?,
                match_key = ?,
                authors = ?,
                genres = ?,
                first_publish_date = ?,
                literary_form = ?
            WHERE id = ?
            """,
            (
                updated_external_key,
                updated_match_key,
                json.dumps(updated_authors, ensure_ascii=False),
                json.dumps(updated_genres, ensure_ascii=False),
                updated_date,
                updated_literary_form,
                int(row["id"]),
            ),
        )

    def _resolve_or_create_work(
        self,
        *,
        title: str,
        authors: list[str | None],
        genres: list[str] | None,
        publish_date: str | None,
        external_key: str | None,
        literary_form: LiteraryForm | None = None,
        preserve_explicit_broad: bool = False,
        private_to_user_id: str | None = None,
    ) -> int:
        clean_title = normalize_title(title)
        clean_external_key = (
            None if private_to_user_id is not None else normalize_work_key(external_key)
        )
        clean_authors = normalize_authors(authors)
        clean_genres = _merge_genres(
            None,
            genres,
            preserve_explicit_broad=preserve_explicit_broad,
        )
        clean_publish_date = normalize_publish_date(publish_date)
        match_key = build_work_match_key(clean_title, clean_authors)

        if private_to_user_id is not None:
            if match_key:
                # 1. Prefer a work already visible to this user (shared or exclusively owned).
                #    Only enrich if the work is exclusively owned by this user — never mutate
                #    a shared work row from a private manual book!
                existing = self._connection.execute(
                    f"{_WORK_SELECT} "
                    "WHERE match_key = ? "
                    "AND ("
                    "NOT EXISTS ("
                    "SELECT 1 FROM books_catalog AS bc_any WHERE bc_any.work_id = works.id"
                    ") "
                    "OR EXISTS ("
                    "SELECT 1 FROM books_catalog AS bc_vis "
                    "WHERE bc_vis.work_id = works.id "
                    "AND (bc_vis.created_by_user_id IS NULL OR bc_vis.created_by_user_id = ?)"
                    ")"
                    ") "
                    "ORDER BY id ASC LIMIT 1",
                    (match_key, private_to_user_id),
                ).fetchone()
                if existing is not None:
                    has_shared_or_other = (
                        self._connection.execute(
                            """
                            SELECT 1
                            FROM books_catalog
                            WHERE work_id = ?
                              AND (
                                  isbn IS NOT NULL
                                  OR created_by_user_id IS NULL
                                  OR created_by_user_id != ?
                              )
                            LIMIT 1
                            """,
                            (int(existing["id"]), private_to_user_id),
                        ).fetchone()
                        is not None
                    )
                    if not has_shared_or_other:
                        self._enrich_work_row(
                            existing,
                            authors=clean_authors,
                            genres=clean_genres,
                            publish_date=clean_publish_date,
                            literary_form=literary_form,
                            preserve_explicit_broad=preserve_explicit_broad,
                        )
                    return int(existing["id"])
        else:
            if clean_external_key is not None:
                existing = self._connection.execute(
                    f"{_WORK_SELECT} WHERE external_key = ?",
                    (clean_external_key,),
                ).fetchone()
                if existing is not None:
                    self._enrich_work_row(
                        existing,
                        authors=clean_authors,
                        genres=clean_genres,
                        publish_date=clean_publish_date,
                        match_key=match_key,
                        literary_form=literary_form,
                        preserve_explicit_broad=preserve_explicit_broad,
                    )
                    return int(existing["id"])

            if match_key:
                external_key_guard = (
                    "AND external_key IS NULL " if clean_external_key is not None else ""
                )
                existing = self._connection.execute(
                    f"{_WORK_SELECT} "
                    f"WHERE match_key = ? {external_key_guard}"
                    "AND NOT EXISTS ("
                    "SELECT 1 FROM books_catalog AS bc_priv "
                    "WHERE bc_priv.work_id = works.id "
                    "AND bc_priv.isbn IS NULL AND bc_priv.created_by_user_id IS NOT NULL"
                    ") "
                    "ORDER BY id ASC LIMIT 1",
                    (match_key,),
                ).fetchone()
                if existing is not None:
                    self._enrich_work_row(
                        existing,
                        authors=clean_authors,
                        genres=clean_genres,
                        publish_date=clean_publish_date,
                        external_key=(
                            clean_external_key if existing["external_key"] is None else None
                        ),
                        literary_form=literary_form,
                        preserve_explicit_broad=preserve_explicit_broad,
                    )
                    return int(existing["id"])

        cursor = self._connection.execute(
            """
            INSERT INTO works (
                external_key, match_key, canonical_title, authors, genres,
                first_publish_date, literary_form
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(external_key) DO NOTHING
            """,
            (
                clean_external_key,
                match_key,
                clean_title,
                json.dumps(clean_authors, ensure_ascii=False),
                json.dumps(clean_genres, ensure_ascii=False),
                clean_publish_date,
                literary_form,
            ),
        )
        if cursor.rowcount == 0 and clean_external_key is not None:
            existing = self._connection.execute(
                f"{_WORK_SELECT} WHERE external_key = ?",
                (clean_external_key,),
            ).fetchone()
            if existing is not None:
                self._enrich_work_row(
                    existing,
                    authors=clean_authors,
                    genres=clean_genres,
                    publish_date=clean_publish_date,
                    match_key=match_key,
                    literary_form=literary_form,
                    preserve_explicit_broad=preserve_explicit_broad,
                )
                return int(existing["id"])
        if cursor.lastrowid is None:
            raise sqlite3.IntegrityError("Work insert did not return a row ID.")
        return cursor.lastrowid

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def get_book_by_id(self, book_id: int) -> Book | None:
        if not _is_positive_id(book_id):
            return None
        row = self._connection.execute(
            f"{_BOOK_SELECT} WHERE books_catalog.id = ?",
            (book_id,),
        ).fetchone()
        return _book_from_row(row) if row is not None else None

    def get_book_by_isbn(self, isbn: str) -> Book | None:
        if not validate_isbn(isbn):
            return None

        canonical_isbn = to_isbn13(isbn)
        row = self._connection.execute(
            f"{_BOOK_SELECT} WHERE books_catalog.isbn = ?",
            (canonical_isbn,),
        ).fetchone()
        return _book_from_row(row) if row is not None else None

    def save_book(self, book: Book) -> int:
        (
            canonical_isbn,
            literary_form,
            book_format,
            page_count,
            duration_minutes,
            language,
            publisher,
            cover_url,
            source,
            created_by_user_id,
        ) = _validate_book_fields(book)
        authors = json.dumps(book.authors, ensure_ascii=False)
        genres = json.dumps(book.genres, ensure_ascii=False) if book.genres is not None else None

        with self._connection:
            if created_by_user_id is not None:
                self._ensure_user(created_by_user_id)

            if canonical_isbn is not None:
                existing_row = self._connection.execute(
                    "SELECT id FROM books_catalog WHERE isbn = ?",
                    (canonical_isbn,),
                ).fetchone()
                if existing_row is not None:
                    return int(existing_row["id"])

            private_owner = (
                created_by_user_id
                if canonical_isbn is None and created_by_user_id is not None
                else None
            )
            work_db_id = self._resolve_or_create_work(
                title=book.title,
                authors=book.authors,
                genres=book.genres,
                publish_date=book.publish_date,
                external_key=book.work_id,
                literary_form=literary_form,
                preserve_explicit_broad=(source == "manual"),
                private_to_user_id=private_owner,
            )

            params = (
                canonical_isbn,
                work_db_id,
                book.title,
                authors,
                genres,
                book.publish_date,
                book_format,
                page_count,
                duration_minutes,
                language,
                publisher,
                cover_url,
                source,
                created_by_user_id,
            )

            if canonical_isbn is not None:
                self._connection.execute(
                    """
                    INSERT INTO books_catalog (
                        isbn, work_id, title, authors, genres, publish_date,
                        format, page_count, duration_minutes, language, publisher,
                        cover_url, source, created_by_user_id
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(isbn) DO NOTHING
                    """,
                    params,
                )
                row = self._connection.execute(
                    "SELECT id FROM books_catalog WHERE isbn = ?",
                    (canonical_isbn,),
                ).fetchone()
                if row is None:
                    raise sqlite3.IntegrityError("Book insert completed without a catalog row.")
                return int(row["id"])

            cursor = self._connection.execute(
                """
                INSERT INTO books_catalog (
                    isbn, work_id, title, authors, genres, publish_date,
                    format, page_count, duration_minutes, language, publisher,
                    cover_url, source, created_by_user_id
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                params,
            )
            if cursor.lastrowid is None:
                raise sqlite3.IntegrityError("Book insert did not return a row ID.")
            return int(cursor.lastrowid)

    def get_work_by_id(self, work_id: int) -> Work | None:
        if not _is_positive_id(work_id):
            return None
        row = self._connection.execute(
            f"{_WORK_SELECT} WHERE id = ?",
            (work_id,),
        ).fetchone()
        return _work_from_row(row) if row is not None else None

    def get_work_for_isbn(self, isbn: str) -> Work | None:
        if not validate_isbn(isbn):
            return None

        canonical_isbn = to_isbn13(isbn)
        row = self._connection.execute(
            """
            SELECT works.id, works.external_key, works.match_key, works.canonical_title,
                   works.authors, works.genres, works.first_publish_date, works.literary_form
            FROM books_catalog
            JOIN works ON works.id = books_catalog.work_id
            WHERE books_catalog.isbn = ?
            """,
            (canonical_isbn,),
        ).fetchone()
        return _work_from_row(row) if row is not None else None

    def list_works(self) -> list[Work]:
        rows = self._connection.execute(
            f"{_WORK_SELECT} ORDER BY canonical_title COLLATE NOCASE ASC, id ASC"
        ).fetchall()
        return [_work_from_row(row) for row in rows]

    def query_works(
        self,
        *,
        q: str | None = None,
        user_id: str | None = None,
        limit: int = DEFAULT_PAGE_LIMIT,
        offset: int = 0,
    ) -> tuple[list[Work], int]:
        valid_limit, valid_offset = _validate_pagination(limit, offset)
        conditions: list[str] = []
        params: list[object] = []

        if user_id is not None:
            clean_user_id = _validate_user_id(user_id)
            conditions.append(
                "(NOT EXISTS ("
                "SELECT 1 FROM books_catalog AS bc_any "
                "WHERE bc_any.work_id = works.id"
                ") OR EXISTS ("
                "SELECT 1 FROM books_catalog AS bc_vis "
                "WHERE bc_vis.work_id = works.id "
                "AND (bc_vis.created_by_user_id IS NULL OR bc_vis.created_by_user_id = ?)"
                "))"
            )
            params.append(clean_user_id)

        if q is not None and q.strip():
            pattern = _escape_like_pattern(q.strip())
            conditions.append(
                "(LOWER(works.canonical_title) LIKE LOWER(?) ESCAPE '\\' "
                "OR EXISTS ("
                "SELECT 1 FROM json_each(works.authors) "
                "WHERE LOWER(json_each.value) LIKE LOWER(?) ESCAPE '\\'"
                "))"
            )
            params.extend([pattern, pattern])

        where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        total_row = self._connection.execute(
            f"SELECT COUNT(*) AS total FROM works {where_sql}",
            tuple(params),
        ).fetchone()
        total = int(total_row["total"]) if total_row is not None else 0

        rows = self._connection.execute(
            f"{_WORK_SELECT} {where_sql} "
            "ORDER BY canonical_title COLLATE NOCASE ASC, id ASC "
            "LIMIT ? OFFSET ?",
            tuple([*params, valid_limit, valid_offset]),
        ).fetchall()
        return [_work_from_row(row) for row in rows], total

    def get_work_editions(
        self,
        work_id: int,
        *,
        user_id: str | None = None,
        tracked_only: bool = False,
    ) -> list[Book]:
        if tracked_only and user_id is None:
            raise ValueError("tracked_only requires user_id.")
        if not _is_positive_id(work_id):
            return []
        if user_id is not None:
            clean_user_id = _validate_user_id(user_id)
            scoped_select = _USER_BOOK_EDITION_SELECT.format(user_param="?")
            if tracked_only:
                rows = self._connection.execute(
                    f"{scoped_select} "
                    "WHERE books_catalog.work_id = ? "
                    "AND (books_catalog.created_by_user_id IS NULL "
                    "OR books_catalog.created_by_user_id = ?) "
                    "AND EXISTS ("
                    "SELECT 1 FROM user_books "
                    "WHERE user_books.book_id = books_catalog.id "
                    "AND user_books.user_id = ?"
                    ") "
                    "ORDER BY (COALESCE(ubo.language, books_catalog.language) IS NULL) ASC, "
                    "COALESCE(ubo.language, books_catalog.language) ASC, "
                    "(books_catalog.isbn IS NULL) ASC, "
                    "books_catalog.isbn ASC, books_catalog.id ASC",
                    (clean_user_id, work_id, clean_user_id, clean_user_id),
                ).fetchall()
            else:
                rows = self._connection.execute(
                    f"{scoped_select} "
                    "WHERE books_catalog.work_id = ? "
                    "AND (books_catalog.created_by_user_id IS NULL "
                    "OR books_catalog.created_by_user_id = ?) "
                    "ORDER BY (COALESCE(ubo.language, books_catalog.language) IS NULL) ASC, "
                    "COALESCE(ubo.language, books_catalog.language) ASC, "
                    "(books_catalog.isbn IS NULL) ASC, "
                    "books_catalog.isbn ASC, books_catalog.id ASC",
                    (clean_user_id, work_id, clean_user_id),
                ).fetchall()
        else:
            rows = self._connection.execute(
                f"{_BOOK_SELECT} "
                "WHERE books_catalog.work_id = ? "
                "ORDER BY (books_catalog.language IS NULL) ASC, "
                "books_catalog.language ASC, (books_catalog.isbn IS NULL) ASC, "
                "books_catalog.isbn ASC, books_catalog.id ASC",
                (work_id,),
            ).fetchall()
        return [_book_from_row(row) for row in rows]

    def link_edition_to_work(self, isbn: str, target_work_id: int) -> None:
        if not validate_isbn(isbn):
            raise ValueError("Cannot link an invalid ISBN.")
        if not _is_positive_id(target_work_id):
            raise ValueError(f"Work {target_work_id} not found.")

        canonical_isbn = to_isbn13(isbn)
        with self._connection:
            edition = self._connection.execute(
                "SELECT id, work_id, authors, genres, publish_date "
                "FROM books_catalog WHERE isbn = ?",
                (canonical_isbn,),
            ).fetchone()
            if edition is None:
                raise ValueError(f"Book with ISBN {canonical_isbn} not found.")

            target_work = self._connection.execute(
                f"{_WORK_SELECT} WHERE id = ?",
                (target_work_id,),
            ).fetchone()
            if target_work is None:
                raise ValueError(f"Work {target_work_id} not found.")

            old_work_id = edition["work_id"]
            if old_work_id == target_work_id:
                return

            self._connection.execute(
                "UPDATE books_catalog SET work_id = ? WHERE id = ?",
                (target_work_id, int(edition["id"])),
            )
            inherited_external_key: str | None = None
            inherited_literary_form: LiteraryForm | None = None
            if old_work_id is not None:
                remaining = self._connection.execute(
                    "SELECT COUNT(*) AS cnt FROM books_catalog WHERE work_id = ?",
                    (int(old_work_id),),
                ).fetchone()
                if remaining is not None and int(remaining["cnt"]) == 0:
                    old_work = self._connection.execute(
                        f"{_WORK_SELECT} WHERE id = ?",
                        (int(old_work_id),),
                    ).fetchone()
                    if old_work is not None:
                        inherited_external_key = old_work["external_key"]
                        inherited_literary_form = _row_get(old_work, "literary_form")
                    self._connection.execute(
                        "DELETE FROM works WHERE id = ?",
                        (int(old_work_id),),
                    )

            self._enrich_work_row(
                target_work,
                authors=normalize_authors(_decode_authors(edition["authors"])),
                genres=_decode_genres(edition["genres"]),
                publish_date=edition["publish_date"],
                external_key=inherited_external_key
                if target_work["external_key"] is None
                else None,
                literary_form=inherited_literary_form,
            )

    def merge_works(self, source_work_id: int, target_work_id: int) -> Work:
        if not _is_positive_id(source_work_id):
            raise ValueError(f"Work {source_work_id} not found.")
        if not _is_positive_id(target_work_id):
            raise ValueError(f"Work {target_work_id} not found.")
        with self._connection:
            source = self._connection.execute(
                f"{_WORK_SELECT} WHERE id = ?",
                (source_work_id,),
            ).fetchone()
            if source is None:
                raise ValueError(f"Work {source_work_id} not found.")

            target = self._connection.execute(
                f"{_WORK_SELECT} WHERE id = ?",
                (target_work_id,),
            ).fetchone()
            if target is None:
                raise ValueError(f"Work {target_work_id} not found.")

            if source_work_id == target_work_id:
                return _work_from_row(target)

            self._connection.execute(
                "UPDATE books_catalog SET work_id = ? WHERE work_id = ?",
                (target_work_id, source_work_id),
            )
            self._connection.execute(
                "DELETE FROM works WHERE id = ?",
                (source_work_id,),
            )
            self._enrich_work_row(
                target,
                authors=normalize_authors(_decode_authors(source["authors"])),
                genres=_decode_genres(source["genres"]),
                publish_date=source["first_publish_date"],
                external_key=source["external_key"] if target["external_key"] is None else None,
                match_key=source["match_key"],
                literary_form=_row_get(source, "literary_form"),
            )
            merged = self._connection.execute(
                f"{_WORK_SELECT} WHERE id = ?",
                (target_work_id,),
            ).fetchone()

        if merged is None:
            raise sqlite3.IntegrityError("Merged work could not be reloaded.")
        return _work_from_row(merged)

    def add_user_book(
        self,
        user_id: str,
        book_id: int,
        status: str = "to_read",
        rating: int | None = None,
        rereads: int = 0,
        notes: str | None = None,
        read_date: str | None = None,
        lent_to: str | None = None,
        lent_date: str | None = None,
    ) -> int:
        (
            clean_user_id,
            validated_status,
            validated_rating,
            validated_rereads,
            clean_notes,
            validated_read_date,
            clean_lent_to,
            clean_lent_date,
        ) = _validate_user_book_fields(
            user_id, status, rating, rereads, notes, read_date, lent_to, lent_date
        )

        with self._connection:
            self._ensure_user(clean_user_id)
            cursor = self._connection.execute(
                """
                INSERT INTO user_books (
                    user_id, book_id, status, rating, rereads, notes, read_date,
                    lent_to, lent_date
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    clean_user_id,
                    book_id,
                    validated_status,
                    validated_rating,
                    validated_rereads,
                    clean_notes,
                    validated_read_date,
                    clean_lent_to,
                    clean_lent_date,
                ),
            )

        if cursor.lastrowid is None:
            raise sqlite3.IntegrityError("User book insert did not return a row ID.")
        return cursor.lastrowid

    def save_user_book(
        self,
        user_id: str,
        book_id: int,
        status: str = "to_read",
        rating: int | None = None,
        rereads: int = 0,
        notes: str | None = None,
        read_date: str | None = None,
        lent_to: str | None = None,
        lent_date: str | None = None,
    ) -> int:
        (
            clean_user_id,
            validated_status,
            validated_rating,
            validated_rereads,
            clean_notes,
            validated_read_date,
            clean_lent_to,
            clean_lent_date,
        ) = _validate_user_book_fields(
            user_id, status, rating, rereads, notes, read_date, lent_to, lent_date
        )

        with self._connection:
            self._ensure_user(clean_user_id)
            self._connection.execute(
                """
                INSERT INTO user_books (
                    user_id, book_id, status, rating, rereads, notes, read_date,
                    lent_to, lent_date
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, book_id) DO UPDATE SET
                    status = excluded.status,
                    rating = excluded.rating,
                    rereads = excluded.rereads,
                    notes = excluded.notes,
                    read_date = excluded.read_date,
                    lent_to = excluded.lent_to,
                    lent_date = excluded.lent_date
                """,
                (
                    clean_user_id,
                    book_id,
                    validated_status,
                    validated_rating,
                    validated_rereads,
                    clean_notes,
                    validated_read_date,
                    clean_lent_to,
                    clean_lent_date,
                ),
            )
            row = self._connection.execute(
                "SELECT id FROM user_books WHERE user_id = ? AND book_id = ?",
                (clean_user_id, book_id),
            ).fetchone()

        if row is None:
            raise sqlite3.IntegrityError("User book save completed without a record row.")
        return int(row["id"])

    def get_user_book_by_id(self, user_id: str, record_id: int) -> UserBook | None:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(record_id):
            return None

        row = self._connection.execute(
            f"{_USER_BOOK_SELECT} WHERE user_books.user_id = ? AND user_books.id = ?",
            (clean_user_id, record_id),
        ).fetchone()
        return _user_book_from_row(row) if row is not None else None

    def get_user_book_by_isbn(self, user_id: str, isbn: str) -> UserBook | None:
        clean_user_id = _validate_user_id(user_id)
        if not validate_isbn(isbn):
            return None

        canonical_isbn = to_isbn13(isbn)
        row = self._connection.execute(
            f"{_USER_BOOK_SELECT} WHERE user_books.user_id = ? AND books_catalog.isbn = ?",
            (clean_user_id, canonical_isbn),
        ).fetchone()
        return _user_book_from_row(row) if row is not None else None

    def list_user_books(self, user_id: str) -> list[UserBook]:
        clean_user_id = _validate_user_id(user_id)
        rows = self._connection.execute(
            f"{_USER_BOOK_SELECT} "
            "WHERE user_books.user_id = ? "
            "ORDER BY books_catalog.title COLLATE NOCASE ASC, user_books.id ASC",
            (clean_user_id,),
        ).fetchall()
        return [_user_book_from_row(row) for row in rows]

    def update_user_book(
        self,
        user_id: str,
        isbn: str,
        *,
        status: str = "to_read",
        rating: int | None = None,
        rereads: int = 0,
        notes: str | None = None,
        read_date: str | None = None,
        lent_to: str | None = None,
        lent_date: str | None = None,
    ) -> UserBook | None:
        (
            clean_user_id,
            validated_status,
            validated_rating,
            validated_rereads,
            clean_notes,
            validated_read_date,
            clean_lent_to,
            clean_lent_date,
        ) = _validate_user_book_fields(
            user_id, status, rating, rereads, notes, read_date, lent_to, lent_date
        )
        if not validate_isbn(isbn):
            return None

        canonical_isbn = to_isbn13(isbn)
        with self._connection:
            cursor = self._connection.execute(
                """
                UPDATE user_books
                SET status = ?,
                    rating = ?,
                    rereads = ?,
                    notes = ?,
                    read_date = ?,
                    lent_to = ?,
                    lent_date = ?
                WHERE user_id = ?
                  AND book_id = (SELECT id FROM books_catalog WHERE isbn = ?)
                """,
                (
                    validated_status,
                    validated_rating,
                    validated_rereads,
                    clean_notes,
                    validated_read_date,
                    clean_lent_to,
                    clean_lent_date,
                    clean_user_id,
                    canonical_isbn,
                ),
            )
            if cursor.rowcount == 0:
                return None

        return self.get_user_book_by_isbn(clean_user_id, canonical_isbn)

    def update_user_book_by_id(
        self,
        user_id: str,
        record_id: int,
        *,
        status: str = "to_read",
        rating: int | None = None,
        rereads: int = 0,
        notes: str | None = None,
        read_date: str | None = None,
        lent_to: str | None = None,
        lent_date: str | None = None,
    ) -> UserBook | None:
        (
            clean_user_id,
            validated_status,
            validated_rating,
            validated_rereads,
            clean_notes,
            validated_read_date,
            clean_lent_to,
            clean_lent_date,
        ) = _validate_user_book_fields(
            user_id, status, rating, rereads, notes, read_date, lent_to, lent_date
        )
        if not _is_positive_id(record_id):
            return None

        with self._connection:
            cursor = self._connection.execute(
                """
                UPDATE user_books
                SET status = ?,
                    rating = ?,
                    rereads = ?,
                    notes = ?,
                    read_date = ?,
                    lent_to = ?,
                    lent_date = ?
                WHERE user_id = ?
                  AND id = ?
                """,
                (
                    validated_status,
                    validated_rating,
                    validated_rereads,
                    clean_notes,
                    validated_read_date,
                    clean_lent_to,
                    clean_lent_date,
                    clean_user_id,
                    record_id,
                ),
            )
            if cursor.rowcount == 0:
                return None

        return self.get_user_book_by_id(clean_user_id, record_id)

    def patch_user_book(
        self,
        user_id: str,
        isbn: str,
        *,
        status: str | _UnsetType = UNSET,
        rating: int | None | _UnsetType = UNSET,
        rereads: int | _UnsetType = UNSET,
        notes: str | None | _UnsetType = UNSET,
        read_date: str | None | _UnsetType = UNSET,
        lent_to: str | None | _UnsetType = UNSET,
        lent_date: str | None | _UnsetType = UNSET,
    ) -> UserBook | None:
        clean_user_id, updates = _validate_user_book_patch_fields(
            user_id,
            status=status,
            rating=rating,
            rereads=rereads,
            notes=notes,
            read_date=read_date,
            lent_to=lent_to,
            lent_date=lent_date,
        )
        if not validate_isbn(isbn):
            return None

        canonical_isbn = to_isbn13(isbn)
        if not updates:
            return self.get_user_book_by_isbn(clean_user_id, canonical_isbn)

        assignments = ", ".join(f"{column} = ?" for column in updates)
        params = [*updates.values(), clean_user_id, canonical_isbn]
        with self._connection:
            cursor = self._connection.execute(
                f"""
                UPDATE user_books
                SET {assignments}
                WHERE user_id = ?
                  AND book_id = (SELECT id FROM books_catalog WHERE isbn = ?)
                """,
                tuple(params),
            )
            if cursor.rowcount == 0:
                return None

        return self.get_user_book_by_isbn(clean_user_id, canonical_isbn)

    def patch_user_book_by_id(
        self,
        user_id: str,
        record_id: int,
        *,
        status: str | _UnsetType = UNSET,
        rating: int | None | _UnsetType = UNSET,
        rereads: int | _UnsetType = UNSET,
        notes: str | None | _UnsetType = UNSET,
        read_date: str | None | _UnsetType = UNSET,
        lent_to: str | None | _UnsetType = UNSET,
        lent_date: str | None | _UnsetType = UNSET,
    ) -> UserBook | None:
        clean_user_id, updates = _validate_user_book_patch_fields(
            user_id,
            status=status,
            rating=rating,
            rereads=rereads,
            notes=notes,
            read_date=read_date,
            lent_to=lent_to,
            lent_date=lent_date,
        )
        if not _is_positive_id(record_id):
            return None

        if not updates:
            return self.get_user_book_by_id(clean_user_id, record_id)

        assignments = ", ".join(f"{column} = ?" for column in updates)
        params = [*updates.values(), clean_user_id, record_id]
        with self._connection:
            cursor = self._connection.execute(
                f"""
                UPDATE user_books
                SET {assignments}
                WHERE user_id = ?
                  AND id = ?
                """,
                tuple(params),
            )
            if cursor.rowcount == 0:
                return None

        return self.get_user_book_by_id(clean_user_id, record_id)

    def patch_book_edition_by_record_id(
        self,
        user_id: str,
        record_id: int,
        *,
        book_format: str | None | _UnsetType = UNSET,
        language: str | None | _UnsetType = UNSET,
        page_count: int | None | _UnsetType = UNSET,
        duration_minutes: int | None | _UnsetType = UNSET,
        publisher: str | None | _UnsetType = UNSET,
        publish_date: str | None | _UnsetType = UNSET,
        cover_url: str | None | _UnsetType = UNSET,
        literary_form: str | None | _UnsetType = UNSET,
        genres: list[str] | None | _UnsetType = UNSET,
        isolate_user_override: bool = False,
    ) -> UserBook | None:
        (
            clean_user_id,
            catalog_updates,
            work_literary_form,
            genres_changed,
        ) = _validate_book_edition_patch_fields(
            user_id,
            book_format=book_format,
            language=language,
            page_count=page_count,
            duration_minutes=duration_minutes,
            publisher=publisher,
            publish_date=publish_date,
            cover_url=cover_url,
            literary_form=literary_form,
            genres=genres,
        )
        if not _is_positive_id(record_id):
            return None

        owner_row = self._connection.execute(
            """
            SELECT books_catalog.id AS book_id,
                   books_catalog.work_id AS work_id,
                   books_catalog.isbn AS isbn,
                   books_catalog.created_by_user_id AS created_by_user_id,
                   books_catalog.format AS format,
                   books_catalog.language AS language,
                   books_catalog.page_count AS page_count,
                   books_catalog.duration_minutes AS duration_minutes,
                   books_catalog.publisher AS publisher,
                   books_catalog.publish_date AS publish_date,
                   books_catalog.cover_url AS cover_url,
                   works.literary_form AS literary_form,
                   books_catalog.genres AS genres
            FROM user_books
            JOIN books_catalog ON books_catalog.id = user_books.book_id
            LEFT JOIN works ON works.id = books_catalog.work_id
            WHERE user_books.user_id = ?
              AND user_books.id = ?
            """,
            (clean_user_id, record_id),
        ).fetchone()
        if owner_row is None:
            return None

        book_id = int(owner_row["book_id"])
        raw_work_id = owner_row["work_id"]
        work_id = int(raw_work_id) if raw_work_id is not None else None

        if not catalog_updates and isinstance(work_literary_form, _UnsetType):
            return self.get_user_book_by_id(clean_user_id, record_id)

        is_private_manual = (
            _row_get(owner_row, "isbn") is None
            and _row_get(owner_row, "created_by_user_id") == clean_user_id
        )
        if is_private_manual and isolate_user_override and work_id is not None:
            shared_work_row = self._connection.execute(
                """
                SELECT 1
                FROM books_catalog
                WHERE work_id = ?
                  AND id != ?
                  AND (
                      isbn IS NOT NULL
                      OR created_by_user_id IS NULL
                      OR created_by_user_id != ?
                  )
                LIMIT 1
                """,
                (work_id, book_id, clean_user_id),
            ).fetchone()
            if shared_work_row is not None:
                is_private_manual = False
        if isolate_user_override and not is_private_manual:
            with self._connection:
                existing_override = self._connection.execute(
                    f"{_EDITION_OVERRIDE_SELECT} WHERE user_id = ? AND book_id = ?",
                    (clean_user_id, book_id),
                ).fetchone()
                merged, has_any = _build_merged_override_fields(
                    existing_override=existing_override,
                    base_row=owner_row,
                    catalog_updates=catalog_updates,
                    work_literary_form=work_literary_form,
                )
                if not has_any:
                    self._connection.execute(
                        "DELETE FROM user_book_overrides WHERE user_id = ? AND book_id = ?",
                        (clean_user_id, book_id),
                    )
                else:
                    genres_json = (
                        json.dumps(merged["genres"], ensure_ascii=False)
                        if merged["genres"] is not None
                        else None
                    )
                    self._connection.execute(
                        """
                        INSERT INTO user_book_overrides (
                            user_id, book_id, format, language, page_count,
                            duration_minutes, publisher, publish_date, cover_url,
                            literary_form, genres, updated_at
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                        ON CONFLICT(user_id, book_id) DO UPDATE SET
                            format = excluded.format,
                            language = excluded.language,
                            page_count = excluded.page_count,
                            duration_minutes = excluded.duration_minutes,
                            publisher = excluded.publisher,
                            publish_date = excluded.publish_date,
                            cover_url = excluded.cover_url,
                            literary_form = excluded.literary_form,
                            genres = excluded.genres,
                            updated_at = CURRENT_TIMESTAMP
                        """,
                        (
                            clean_user_id,
                            book_id,
                            merged["format"],
                            merged["language"],
                            merged["page_count"],
                            merged["duration_minutes"],
                            merged["publisher"],
                            merged["publish_date"],
                            merged["cover_url"],
                            merged["literary_form"],
                            genres_json,
                        ),
                    )
            return self.get_user_book_by_id(clean_user_id, record_id)

        with self._connection:
            if catalog_updates:
                sql_values: dict[str, Any] = {}
                for column, value in catalog_updates.items():
                    if column == "genres":
                        sql_values[column] = (
                            json.dumps(value, ensure_ascii=False) if value is not None else None
                        )
                    else:
                        sql_values[column] = value
                assignments = ", ".join(f"{column} = ?" for column in sql_values)
                params = [*sql_values.values(), book_id]
                self._connection.execute(
                    f"""
                    UPDATE books_catalog
                    SET {assignments}
                    WHERE id = ?
                    """,
                    tuple(params),
                )

            if work_id is not None and not isinstance(work_literary_form, _UnsetType):
                self._connection.execute(
                    """
                    UPDATE works
                    SET literary_form = ?
                    WHERE id = ?
                    """,
                    (work_literary_form, work_id),
                )

            if work_id is not None and genres_changed:
                edition_genre_rows = self._connection.execute(
                    "SELECT genres FROM books_catalog WHERE work_id = ?",
                    (work_id,),
                ).fetchall()
                merged_work_genres: list[str] = []
                for edition_row in edition_genre_rows:
                    merged_work_genres = _merge_genres(
                        merged_work_genres,
                        _decode_genres(edition_row["genres"]),
                        preserve_explicit_broad=True,
                    )
                self._connection.execute(
                    """
                    UPDATE works
                    SET genres = ?
                    WHERE id = ?
                    """,
                    (json.dumps(merged_work_genres, ensure_ascii=False), work_id),
                )

        return self.get_user_book_by_id(clean_user_id, record_id)

    def delete_user_book_override_by_record_id(
        self,
        user_id: str,
        record_id: int,
    ) -> UserBook | None:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(record_id):
            return None
        owner_row = self._connection.execute(
            "SELECT book_id FROM user_books WHERE user_id = ? AND id = ?",
            (clean_user_id, record_id),
        ).fetchone()
        if owner_row is None:
            return None
        book_id = int(owner_row["book_id"])
        with self._connection:
            self._connection.execute(
                "DELETE FROM user_book_overrides WHERE user_id = ? AND book_id = ?",
                (clean_user_id, book_id),
            )
        return self.get_user_book_by_id(clean_user_id, record_id)

    def get_edition_consensus_inputs(
        self,
        user_id: str,
        record_id: int,
    ) -> tuple[Book, list[EditionOverride]] | None:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(record_id):
            return None
        owner_row = self._connection.execute(
            """
            SELECT books_catalog.id AS book_id,
                   books_catalog.isbn AS isbn,
                   books_catalog.created_by_user_id AS created_by_user_id
            FROM user_books
            JOIN books_catalog ON books_catalog.id = user_books.book_id
            WHERE user_books.user_id = ? AND user_books.id = ?
            """,
            (clean_user_id, record_id),
        ).fetchone()
        if owner_row is None:
            return None
        if owner_row["isbn"] is None and owner_row["created_by_user_id"] == clean_user_id:
            return None

        record = self.get_user_book_by_id(clean_user_id, record_id)
        if record is None:
            return None

        override_rows = self._connection.execute(
            f"{_EDITION_OVERRIDE_SELECT} WHERE book_id = ? ORDER BY id ASC",
            (int(owner_row["book_id"]),),
        ).fetchall()
        return record.book, [_edition_override_from_row(row) for row in override_rows]

    def count_user_books(self, user_id: str) -> int:
        clean_user_id = _validate_user_id(user_id)
        row = self._connection.execute(
            "SELECT COUNT(*) AS total FROM user_books WHERE user_id = ?",
            (clean_user_id,),
        ).fetchone()
        return int(row["total"]) if row is not None else 0

    def _cleanup_after_user_book_delete(
        self,
        *,
        user_id: str,
        book_id: int,
        isbn: str | None,
        work_id: int | None,
        created_by_user_id: str | None,
    ) -> None:
        self._connection.execute(
            "DELETE FROM user_book_overrides WHERE user_id = ? AND book_id = ?",
            (user_id, book_id),
        )
        if isbn is None and created_by_user_id == user_id:
            self._connection.execute(
                """
                DELETE FROM books_catalog
                WHERE id = ?
                  AND isbn IS NULL
                  AND NOT EXISTS (SELECT 1 FROM user_books WHERE book_id = ?)
                """,
                (book_id, book_id),
            )
            if work_id is not None:
                self._connection.execute(
                    """
                    DELETE FROM works
                    WHERE id = ?
                      AND NOT EXISTS (SELECT 1 FROM books_catalog WHERE work_id = ?)
                    """,
                    (work_id, work_id),
                )

    def delete_user_book(self, user_id: str, isbn: str) -> bool:
        clean_user_id = _validate_user_id(user_id)
        if not validate_isbn(isbn):
            return False

        canonical_isbn = to_isbn13(isbn)
        with self._connection:
            target = self._connection.execute(
                """
                SELECT user_books.id AS record_id,
                       books_catalog.id AS book_id,
                       books_catalog.isbn AS isbn,
                       books_catalog.work_id AS work_id,
                       books_catalog.created_by_user_id AS created_by_user_id
                FROM user_books
                JOIN books_catalog ON books_catalog.id = user_books.book_id
                WHERE user_books.user_id = ?
                  AND books_catalog.isbn = ?
                """,
                (clean_user_id, canonical_isbn),
            ).fetchone()
            if target is None:
                return False
            cursor = self._connection.execute(
                "DELETE FROM user_books WHERE user_id = ? AND id = ?",
                (clean_user_id, int(target["record_id"])),
            )
            if cursor.rowcount == 0:
                return False
            self._cleanup_after_user_book_delete(
                user_id=clean_user_id,
                book_id=int(target["book_id"]),
                isbn=target["isbn"],
                work_id=int(target["work_id"]) if target["work_id"] is not None else None,
                created_by_user_id=target["created_by_user_id"],
            )
        return True

    def delete_user_book_by_id(self, user_id: str, record_id: int) -> bool:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(record_id):
            return False

        with self._connection:
            target = self._connection.execute(
                """
                SELECT books_catalog.id AS book_id,
                       books_catalog.isbn AS isbn,
                       books_catalog.work_id AS work_id,
                       books_catalog.created_by_user_id AS created_by_user_id
                FROM user_books
                JOIN books_catalog ON books_catalog.id = user_books.book_id
                WHERE user_books.user_id = ?
                  AND user_books.id = ?
                """,
                (clean_user_id, record_id),
            ).fetchone()
            if target is None:
                return False
            cursor = self._connection.execute(
                """
                DELETE FROM user_books
                WHERE user_id = ?
                  AND id = ?
                """,
                (clean_user_id, record_id),
            )
            if cursor.rowcount == 0:
                return False
            self._cleanup_after_user_book_delete(
                user_id=clean_user_id,
                book_id=int(target["book_id"]),
                isbn=target["isbn"],
                work_id=int(target["work_id"]) if target["work_id"] is not None else None,
                created_by_user_id=target["created_by_user_id"],
            )
        return True

    def query_user_books(
        self,
        user_id: str,
        *,
        q: str | None = None,
        title: str | None = None,
        author: str | None = None,
        genre: str | None = None,
        status: str | None = None,
        min_rating: int | None = None,
        language: str | None = None,
        literary_form: str | None = None,
        book_format: str | None = None,
        shelf: str | None = None,
        lent: bool | None = None,
        sort_by: str = "title",
        sort_dir: str = "asc",
        limit: int = DEFAULT_PAGE_LIMIT,
        offset: int = 0,
    ) -> tuple[list[UserBook], int]:
        clean_user_id = _validate_user_id(user_id)
        valid_limit, valid_offset = _validate_pagination(limit, offset)

        order_key = (sort_by.strip().lower(), sort_dir.strip().lower())
        if order_key not in _USER_BOOK_ORDER_BY:
            raise ValueError(f"Invalid sort options ({sort_by!r}, {sort_dir!r}).")
        order_by_sql = _USER_BOOK_ORDER_BY[order_key]

        conditions: list[str] = ["user_books.user_id = ?"]
        params: list[object] = [clean_user_id]
        impossible_match = False

        if q is not None and q.strip():
            q_clean = q.strip()
            q_pattern = _escape_like_pattern(q_clean)
            q_clauses = [
                "LOWER(books_catalog.title) LIKE LOWER(?) ESCAPE '\\'",
                (
                    "EXISTS ("
                    "SELECT 1 FROM json_each(books_catalog.authors) "
                    "WHERE LOWER(json_each.value) LIKE LOWER(?) ESCAPE '\\'"
                    ")"
                ),
            ]
            params.extend([q_pattern, q_pattern])
            exact_isbn13, isbn_fragment = _extract_isbn_search_terms(q_clean)
            if exact_isbn13 is not None:
                q_clauses.append("books_catalog.isbn = ?")
                params.append(exact_isbn13)
            elif isbn_fragment is not None:
                q_clauses.append("books_catalog.isbn LIKE ? ESCAPE '\\'")
                params.append(_escape_like_pattern(isbn_fragment))
            conditions.append(f"({' OR '.join(q_clauses)})")

        if title is not None and title.strip():
            conditions.append("LOWER(books_catalog.title) LIKE LOWER(?) ESCAPE '\\'")
            params.append(_escape_like_pattern(title.strip()))

        if author is not None and author.strip():
            conditions.append(
                "EXISTS ("
                "SELECT 1 FROM json_each(books_catalog.authors) "
                "WHERE LOWER(json_each.value) LIKE LOWER(?) ESCAPE '\\'"
                ")"
            )
            params.append(_escape_like_pattern(author.strip()))

        if genre is not None and genre.strip():
            target_genre = normalize_genre_filter(genre)
            if target_genre is None:
                impossible_match = True
            else:
                conditions.append(
                    "COALESCE(ubo.genres, books_catalog.genres) IS NOT NULL "
                    "AND EXISTS ("
                    "SELECT 1 FROM json_each(COALESCE(ubo.genres, books_catalog.genres)) "
                    "WHERE LOWER(json_each.value) = LOWER(?)"
                    ")"
                )
                params.append(target_genre)

        if status is not None and status.strip():
            conditions.append("user_books.status = ?")
            params.append(validate_reading_status(status))

        if min_rating is not None:
            validated_min_rating = validate_rating(min_rating)
            conditions.append("user_books.rating >= ?")
            params.append(validated_min_rating)

        if language is not None and language.strip():
            target_language = normalize_language(language) or language.strip().lower()
            conditions.append("LOWER(COALESCE(ubo.language, books_catalog.language)) = LOWER(?)")
            params.append(target_language)

        if literary_form is not None and literary_form.strip():
            validated_literary_form = validate_literary_form(literary_form)
            conditions.append("COALESCE(ubo.literary_form, works.literary_form) = ?")
            params.append(validated_literary_form)

        if book_format is not None and book_format.strip():
            validated_format = validate_book_format(book_format)
            conditions.append("COALESCE(ubo.format, books_catalog.format) = ?")
            params.append(validated_format)

        if shelf is not None and shelf.strip():
            shelf_slug = shelf.strip().lower()
            conditions.append(
                "EXISTS ("
                "SELECT 1 FROM user_book_shelves ubs "
                "JOIN user_shelves us ON us.id = ubs.shelf_id "
                "WHERE ubs.user_book_id = user_books.id "
                "AND us.user_id = ? AND LOWER(us.slug) = ?"
                ")"
            )
            params.extend([clean_user_id, shelf_slug])

        if lent is True:
            conditions.append("user_books.lent_to IS NOT NULL")
        elif lent is False:
            conditions.append("user_books.lent_to IS NULL")

        if impossible_match:
            return [], 0

        where_sql = " AND ".join(conditions)
        total_row = self._connection.execute(
            "SELECT COUNT(*) AS total "
            "FROM user_books "
            "JOIN books_catalog ON books_catalog.id = user_books.book_id "
            "LEFT JOIN works ON works.id = books_catalog.work_id "
            "LEFT JOIN user_book_overrides ubo "
            "ON ubo.user_id = user_books.user_id AND ubo.book_id = books_catalog.id "
            f"WHERE {where_sql}",
            tuple(params),
        ).fetchone()
        total = int(total_row["total"]) if total_row is not None else 0

        rows = self._connection.execute(
            f"{_USER_BOOK_SELECT} WHERE {where_sql} ORDER BY {order_by_sql} LIMIT ? OFFSET ?",
            tuple([*params, valid_limit, valid_offset]),
        ).fetchall()
        return [_user_book_from_row(row) for row in rows], total

    @staticmethod
    def _work_ranking_from_row(row: sqlite3.Row) -> WorkRanking:
        isbns = sorted(row["tracked_isbns"].split(",")) if row["tracked_isbns"] else []
        return WorkRanking(
            work=_work_from_row(row, id_column="work_id"),
            edition_count=int(row["edition_count"]),
            tracked_editions=int(row["tracked_editions"]),
            best_rating=int(row["best_rating"]) if row["best_rating"] is not None else None,
            average_rating=float(row["average_rating"])
            if row["average_rating"] is not None
            else None,
            total_rereads=int(row["total_rereads"]),
            isbns=isbns,
        )

    def list_user_work_rankings(self, user_id: str) -> list[WorkRanking]:
        clean_user_id = _validate_user_id(user_id)
        rows = self._connection.execute(
            """
            SELECT works.id AS work_id,
                   works.external_key,
                   works.match_key,
                   works.canonical_title,
                   works.authors,
                   COALESCE(MAX(ubo.genres), works.genres) AS genres,
                   works.first_publish_date,
                   COALESCE(MAX(ubo.literary_form), works.literary_form) AS literary_form,
                   (
                       SELECT COUNT(*)
                       FROM books_catalog AS bc_all
                       WHERE bc_all.work_id = works.id
                         AND (bc_all.created_by_user_id IS NULL OR bc_all.created_by_user_id = ?)
                   ) AS edition_count,
                   COUNT(user_books.id) AS tracked_editions,
                   MAX(user_books.rating) AS best_rating,
                   AVG(user_books.rating) AS average_rating,
                   COALESCE(SUM(user_books.rereads), 0) AS total_rereads,
                   GROUP_CONCAT(books_catalog.isbn, ',') AS tracked_isbns
            FROM user_books
            JOIN books_catalog ON books_catalog.id = user_books.book_id
            JOIN works ON works.id = books_catalog.work_id
            LEFT JOIN user_book_overrides ubo
                   ON ubo.user_id = user_books.user_id AND ubo.book_id = books_catalog.id
            WHERE user_books.user_id = ?
            GROUP BY works.id
            ORDER BY (MAX(user_books.rating) IS NULL) ASC,
                     MAX(user_books.rating) DESC,
                     AVG(user_books.rating) DESC,
                     works.canonical_title COLLATE NOCASE ASC,
                     works.id ASC
            """,
            (clean_user_id, clean_user_id),
        ).fetchall()
        return [self._work_ranking_from_row(row) for row in rows]

    def query_user_work_rankings(
        self,
        user_id: str,
        *,
        limit: int = DEFAULT_PAGE_LIMIT,
        offset: int = 0,
    ) -> tuple[list[WorkRanking], int]:
        clean_user_id = _validate_user_id(user_id)
        valid_limit, valid_offset = _validate_pagination(limit, offset)
        total_row = self._connection.execute(
            """
            SELECT COUNT(DISTINCT books_catalog.work_id) AS total
            FROM user_books
            JOIN books_catalog ON books_catalog.id = user_books.book_id
            JOIN works ON works.id = books_catalog.work_id
            WHERE user_books.user_id = ?
            """,
            (clean_user_id,),
        ).fetchone()
        total = int(total_row["total"]) if total_row is not None else 0

        rows = self._connection.execute(
            """
            SELECT works.id AS work_id,
                   works.external_key,
                   works.match_key,
                   works.canonical_title,
                   works.authors,
                   COALESCE(MAX(ubo.genres), works.genres) AS genres,
                   works.first_publish_date,
                   COALESCE(MAX(ubo.literary_form), works.literary_form) AS literary_form,
                   (
                       SELECT COUNT(*)
                       FROM books_catalog AS bc_all
                       WHERE bc_all.work_id = works.id
                         AND (bc_all.created_by_user_id IS NULL OR bc_all.created_by_user_id = ?)
                   ) AS edition_count,
                   COUNT(user_books.id) AS tracked_editions,
                   MAX(user_books.rating) AS best_rating,
                   AVG(user_books.rating) AS average_rating,
                   COALESCE(SUM(user_books.rereads), 0) AS total_rereads,
                   GROUP_CONCAT(books_catalog.isbn, ',') AS tracked_isbns
            FROM user_books
            JOIN books_catalog ON books_catalog.id = user_books.book_id
            JOIN works ON works.id = books_catalog.work_id
            LEFT JOIN user_book_overrides ubo
                   ON ubo.user_id = user_books.user_id AND ubo.book_id = books_catalog.id
            WHERE user_books.user_id = ?
            GROUP BY works.id
            ORDER BY (MAX(user_books.rating) IS NULL) ASC,
                     MAX(user_books.rating) DESC,
                     AVG(user_books.rating) DESC,
                     works.canonical_title COLLATE NOCASE ASC,
                     works.id ASC
            LIMIT ? OFFSET ?
            """,
            (clean_user_id, clean_user_id, valid_limit, valid_offset),
        ).fetchall()
        return [self._work_ranking_from_row(row) for row in rows], total

    def normalize_catalog(
        self,
        provider: BookProvider | None = None,
    ) -> CatalogNormalizationSummary:
        editions_scanned = 0
        editions_updated = 0
        editions_refreshed = 0
        works_updated = 0
        works_merged = 0
        skipped_isbn_conflicts = 0
        discovered_work_links: list[tuple[str, str]] = []

        edition_rows = self._connection.execute(
            """
            SELECT books_catalog.id,
                   books_catalog.isbn,
                   books_catalog.work_id,
                   books_catalog.title,
                   books_catalog.authors,
                   books_catalog.genres,
                   books_catalog.publish_date,
                   works.literary_form AS literary_form,
                   books_catalog.format,
                   books_catalog.page_count,
                   books_catalog.duration_minutes,
                   books_catalog.language,
                   books_catalog.publisher,
                   books_catalog.cover_url,
                   books_catalog.source,
                   books_catalog.created_by_user_id,
                   works.external_key AS work_external_key
            FROM books_catalog
            LEFT JOIN works ON works.id = books_catalog.work_id
            ORDER BY books_catalog.id ASC
            """
        ).fetchall()

        fetched_by_row_id: dict[int, Book | None] = {}
        if provider is not None:
            existing_isbns = {
                str(r["isbn"]): int(r["id"]) for r in edition_rows if r["isbn"] is not None
            }
            for row in edition_rows:
                row_id = int(row["id"])
                stored_isbn = row["isbn"]
                if not isinstance(stored_isbn, str) or not stored_isbn.strip():
                    continue
                normalized = normalize_book(_book_from_row(row))
                lookup_isbn = stored_isbn
                if (
                    normalized.isbn is not None
                    and normalized.isbn != stored_isbn
                    and validate_isbn(stored_isbn)
                ):
                    conflict_id = existing_isbns.get(normalized.isbn)
                    if conflict_id is None or conflict_id == row_id:
                        lookup_isbn = normalized.isbn
                needs_refresh = (
                    normalized.work_id is None
                    or normalized.format is None
                    or (normalized.page_count is None and normalized.duration_minutes is None)
                    or normalized.language is None
                    or normalized.publisher is None
                )
                if needs_refresh and validate_isbn(lookup_isbn):
                    try:
                        fetched_by_row_id[row_id] = provider.get_by_isbn(lookup_isbn)
                    except ProviderUnavailableError:
                        fetched_by_row_id[row_id] = None

        with self._connection:
            for row in edition_rows:
                editions_scanned += 1
                row_id = int(row["id"])
                stored_isbn: str | None = row["isbn"]
                current_book = _book_from_row(row)
                normalized = normalize_book(current_book)

                target_isbn = stored_isbn
                if (
                    stored_isbn is not None
                    and normalized.isbn is not None
                    and normalized.isbn != stored_isbn
                    and validate_isbn(stored_isbn)
                ):
                    conflict = self._connection.execute(
                        "SELECT id FROM books_catalog WHERE isbn = ? AND id != ?",
                        (normalized.isbn, row_id),
                    ).fetchone()
                    if conflict is None:
                        target_isbn = normalized.isbn
                    else:
                        skipped_isbn_conflicts += 1

                title = normalized.title
                authors = normalized.authors
                genres = (
                    normalize_genres(current_book.genres, preserve_explicit_broad=True)
                    if current_book.source == "manual" and current_book.isbn is None
                    else normalized.genres
                )
                publish_date = normalized.publish_date
                literary_form = normalized.literary_form
                book_format = normalized.format
                page_count = normalized.page_count
                language = normalized.language
                publisher = normalized.publisher
                cover_url = normalized.cover_url
                work_external_key = normalized.work_id

                fetched = fetched_by_row_id.get(row_id)
                if fetched is not None:
                    clean_fetched = normalize_book(fetched)
                    refreshed = False
                    if title == "Unknown title" and clean_fetched.title != "Unknown title":
                        title = clean_fetched.title
                        refreshed = True
                    if not authors and clean_fetched.authors:
                        authors = clean_fetched.authors
                        refreshed = True
                    if not genres and clean_fetched.genres:
                        genres = clean_fetched.genres
                        refreshed = True
                    if publish_date is None and clean_fetched.publish_date is not None:
                        publish_date = clean_fetched.publish_date
                        refreshed = True
                    if literary_form is None and clean_fetched.literary_form is not None:
                        literary_form = clean_fetched.literary_form
                        refreshed = True
                    if book_format is None and clean_fetched.format is not None:
                        book_format = clean_fetched.format
                        refreshed = True
                    if (
                        page_count is None
                        and normalized.duration_minutes is None
                        and isinstance(clean_fetched.page_count, int)
                        and not isinstance(clean_fetched.page_count, bool)
                        and 1 <= clean_fetched.page_count <= MAX_PAGE_NUMBER
                    ):
                        page_count = clean_fetched.page_count
                        refreshed = True
                    if language is None and clean_fetched.language is not None:
                        language = clean_fetched.language
                        refreshed = True
                    if publisher is None and clean_fetched.publisher is not None:
                        publisher = clean_fetched.publisher
                        refreshed = True
                    if cover_url is None and clean_fetched.cover_url is not None:
                        try:
                            cover_url = validate_cover_url(clean_fetched.cover_url)
                            refreshed = cover_url is not None
                        except ValueError:
                            pass
                    if work_external_key is None and clean_fetched.work_id is not None:
                        work_external_key = clean_fetched.work_id
                        refreshed = True
                    if refreshed:
                        editions_refreshed += 1

                authors_json = json.dumps(authors, ensure_ascii=False)
                genres_json = json.dumps(genres, ensure_ascii=False) if genres is not None else None
                edition_changed = (
                    target_isbn != stored_isbn
                    or title != row["title"]
                    or authors_json != row["authors"]
                    or genres_json != row["genres"]
                    or publish_date != row["publish_date"]
                    or book_format != row["format"]
                    or page_count != row["page_count"]
                    or language != row["language"]
                    or publisher != row["publisher"]
                    or cover_url != row["cover_url"]
                )
                if edition_changed:
                    self._connection.execute(
                        """
                        UPDATE books_catalog
                        SET isbn = ?,
                            title = ?,
                            authors = ?,
                            genres = ?,
                            publish_date = ?,
                            format = ?,
                            page_count = ?,
                            language = ?,
                            publisher = ?,
                            cover_url = ?
                        WHERE id = ?
                        """,
                        (
                            target_isbn,
                            title,
                            authors_json,
                            genres_json,
                            publish_date,
                            book_format,
                            page_count,
                            language,
                            publisher,
                            cover_url,
                            row_id,
                        ),
                    )
                    editions_updated += 1

                work_key_changed = work_external_key != row["work_external_key"]
                literary_form_changed = literary_form != row["literary_form"]
                if target_isbn is not None and work_external_key is not None and work_key_changed:
                    discovered_work_links.append((target_isbn, work_external_key))

                if row["work_id"] is not None and (
                    edition_changed or work_key_changed or literary_form_changed
                ):
                    work_row = self._connection.execute(
                        f"{_WORK_SELECT} WHERE id = ?",
                        (int(row["work_id"]),),
                    ).fetchone()
                    if work_row is not None:
                        before = (
                            work_row["authors"],
                            work_row["genres"],
                            work_row["first_publish_date"],
                            work_row["literary_form"],
                        )
                        self._enrich_work_row(
                            work_row,
                            authors=normalize_authors(authors),
                            genres=genres,
                            publish_date=publish_date,
                            literary_form=literary_form,
                        )
                        after_row = self._connection.execute(
                            f"{_WORK_SELECT} WHERE id = ?",
                            (int(row["work_id"]),),
                        ).fetchone()
                        if (
                            after_row is not None
                            and (
                                after_row["authors"],
                                after_row["genres"],
                                after_row["first_publish_date"],
                                after_row["literary_form"],
                            )
                            != before
                        ):
                            works_updated += 1

            work_ids = [
                int(row["id"])
                for row in self._connection.execute(
                    "SELECT id FROM works ORDER BY id ASC"
                ).fetchall()
            ]
            for work_id in work_ids:
                work_row = self._connection.execute(
                    f"{_WORK_SELECT} WHERE id = ?",
                    (work_id,),
                ).fetchone()
                if work_row is None:
                    continue

                clean_title = normalize_title(work_row["canonical_title"])
                clean_authors = normalize_authors(_decode_authors(work_row["authors"]))
                has_private_manual_edition = (
                    self._connection.execute(
                        "SELECT 1 FROM books_catalog WHERE work_id = ? "
                        "AND source = 'manual' AND isbn IS NULL LIMIT 1",
                        (work_id,),
                    ).fetchone()
                    is not None
                )
                clean_genres = _merge_genres(
                    None,
                    _decode_genres(work_row["genres"]),
                    preserve_explicit_broad=has_private_manual_edition,
                )
                clean_date = normalize_publish_date(work_row["first_publish_date"])
                clean_external_key = normalize_work_key(work_row["external_key"])
                clean_match_key = build_work_match_key(clean_title, clean_authors)
                clean_literary_form = normalize_literary_form(work_row["literary_form"])
                authors_json = json.dumps(clean_authors, ensure_ascii=False)
                genres_json = json.dumps(clean_genres, ensure_ascii=False)

                if clean_external_key is not None:
                    conflict_work = self._connection.execute(
                        f"{_WORK_SELECT} WHERE external_key = ? AND id != ?",
                        (clean_external_key, work_id),
                    ).fetchone()
                    if conflict_work is not None:
                        target_work_id = int(conflict_work["id"])
                        self._connection.execute(
                            "UPDATE books_catalog SET work_id = ? WHERE work_id = ?",
                            (target_work_id, work_id),
                        )
                        self._connection.execute(
                            "DELETE FROM works WHERE id = ?",
                            (work_id,),
                        )
                        self._enrich_work_row(
                            conflict_work,
                            authors=clean_authors,
                            genres=clean_genres,
                            publish_date=clean_date,
                            match_key=clean_match_key,
                            literary_form=clean_literary_form,
                        )
                        works_merged += 1
                        continue

                if (
                    clean_title != work_row["canonical_title"]
                    or authors_json != work_row["authors"]
                    or genres_json != work_row["genres"]
                    or clean_date != work_row["first_publish_date"]
                    or clean_external_key != work_row["external_key"]
                    or clean_match_key != work_row["match_key"]
                    or clean_literary_form != work_row["literary_form"]
                ):
                    self._connection.execute(
                        """
                        UPDATE works
                        SET external_key = ?,
                            match_key = ?,
                            canonical_title = ?,
                            authors = ?,
                            genres = ?,
                            first_publish_date = ?,
                            literary_form = ?
                        WHERE id = ?
                        """,
                        (
                            clean_external_key,
                            clean_match_key,
                            clean_title,
                            authors_json,
                            genres_json,
                            clean_date,
                            clean_literary_form,
                            work_id,
                        ),
                    )
                    works_updated += 1

        for isbn, external_key in discovered_work_links:
            if not validate_isbn(isbn):
                continue
            current_work = self.get_work_for_isbn(isbn)
            if current_work is None or current_work.external_key == external_key:
                continue
            target_row = self._connection.execute(
                f"{_WORK_SELECT} WHERE external_key = ?",
                (external_key,),
            ).fetchone()
            if target_row is not None and int(target_row["id"]) != current_work.id:
                self.link_edition_to_work(isbn, int(target_row["id"]))
                if self.get_work_by_id(current_work.id) is None:
                    works_merged += 1
            elif current_work.external_key is None:
                with self._connection:
                    self._connection.execute(
                        "UPDATE works SET external_key = ? WHERE id = ?",
                        (external_key, current_work.id),
                    )
                works_updated += 1

        private_work_ids = {
            int(row["work_id"])
            for row in self._connection.execute(
                """
                SELECT DISTINCT work_id
                FROM books_catalog
                WHERE work_id IS NOT NULL
                  AND isbn IS NULL
                  AND created_by_user_id IS NOT NULL
                """
            ).fetchall()
        }
        match_groups: dict[str, list[Work]] = {}
        for work in self.list_works():
            if work.match_key and work.id not in private_work_ids:
                match_groups.setdefault(work.match_key, []).append(work)
        for grouped_works in match_groups.values():
            if len(grouped_works) < 2:
                continue
            distinct_ext_keys = {
                w.external_key for w in grouped_works if w.external_key is not None
            }
            if len(distinct_ext_keys) > 1:
                continue
            ordered_works = sorted(grouped_works, key=lambda w: w.id)
            target_id = ordered_works[0].id
            for source_work in ordered_works[1:]:
                self.merge_works(source_work.id, target_id)
                works_merged += 1

        return CatalogNormalizationSummary(
            editions_scanned=editions_scanned,
            editions_updated=editions_updated,
            editions_refreshed=editions_refreshed,
            works_updated=works_updated,
            works_merged=works_merged,
            skipped_isbn_conflicts=skipped_isbn_conflicts,
            dry_run=False,
        )

    def search_by_title(self, query: str) -> list[Book]:
        query = query.replace("\x00", "").strip()
        if not query:
            return []

        escaped_query = query.replace('"', '""')
        fts_query = f'"{escaped_query}"'
        rows = self._connection.execute(
            """
            SELECT books_catalog.isbn, books_catalog.title, books_catalog.authors,
                   books_catalog.genres, books_catalog.publish_date,
                   works.literary_form AS literary_form, books_catalog.format,
                   books_catalog.page_count, books_catalog.duration_minutes,
                   books_catalog.language, books_catalog.publisher, books_catalog.cover_url,
                   books_catalog.source, books_catalog.created_by_user_id,
                   works.external_key AS work_external_key
            FROM books_catalog_fts
            JOIN books_catalog ON books_catalog.id = books_catalog_fts.rowid
            LEFT JOIN works ON works.id = books_catalog.work_id
            WHERE books_catalog_fts MATCH ?
            ORDER BY rank
            """,
            (fts_query,),
        ).fetchall()
        return [_book_from_row(row) for row in rows]

    def list_user_analytics_entries(self, user_id: str) -> list[AnalyticsEntry]:
        clean_user_id = _validate_user_id(user_id)
        rows = self._connection.execute(
            f"{_ANALYTICS_ENTRY_SELECT} WHERE user_books.user_id = ? ORDER BY user_books.id ASC",
            (clean_user_id,),
        ).fetchall()
        return [_analytics_entry_from_row(row) for row in rows]

    def list_user_analytics_sessions(self, user_id: str) -> list[AnalyticsSession]:
        clean_user_id = _validate_user_id(user_id)
        rows = self._connection.execute(
            f"{_ANALYTICS_SESSION_SELECT} "
            "WHERE user_books.user_id = ? "
            "ORDER BY reading_sessions.session_date DESC, reading_sessions.id DESC",
            (clean_user_id,),
        ).fetchall()
        return [_analytics_session_from_row(row) for row in rows]

    def add_reading_session(
        self,
        user_id: str,
        record_id: int,
        *,
        session_date: str,
        pages_read: int | None = None,
        current_page: int | None = None,
        duration_minutes: int | None = None,
        current_chapter: str | None = None,
        notes: str | None = None,
    ) -> tuple[ReadingSession, UserBook] | None:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(record_id):
            return None
        (
            valid_date,
            valid_pages,
            valid_current_page,
            valid_duration,
            valid_chapter,
            valid_notes,
        ) = validate_reading_session_fields(
            session_date=session_date,
            pages_read=pages_read,
            current_page=current_page,
            duration_minutes=duration_minutes,
            current_chapter=current_chapter,
            notes=notes,
        )

        with self._connection:
            existing = self._connection.execute(
                "SELECT id, status FROM user_books WHERE id = ? AND user_id = ?",
                (record_id, clean_user_id),
            ).fetchone()
            if existing is None:
                return None

            cursor = self._connection.execute(
                """
                INSERT INTO reading_sessions (
                    user_book_id, session_date, pages_read, current_page,
                    duration_minutes, current_chapter, notes
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    valid_date,
                    valid_pages,
                    valid_current_page,
                    valid_duration,
                    valid_chapter,
                    valid_notes,
                ),
            )
            session_id = cursor.lastrowid
            if session_id is None:
                raise RuntimeError("Failed to persist reading session.")

            if str(existing["status"]) == "to_read":
                self._connection.execute(
                    "UPDATE user_books SET status = 'reading' WHERE id = ? AND user_id = ?",
                    (record_id, clean_user_id),
                )

            session_row = self._connection.execute(
                f"{_READING_SESSION_SELECT} WHERE id = ?",
                (int(session_id),),
            ).fetchone()

        if session_row is None:
            raise RuntimeError("Saved reading session could not be read back.")
        updated_record = self.get_user_book_by_id(clean_user_id, record_id)
        if updated_record is None:
            raise RuntimeError("Parent reading record disappeared after session save.")
        return _reading_session_from_row(session_row), updated_record

    def add_reading_sessions_bulk(
        self,
        user_id: str,
        record_id: int,
        sessions: Sequence[Mapping[str, Any]],
        *,
        promote_to_read: bool = False,
    ) -> int:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(record_id) or not sessions:
            return 0
        validated_rows = [
            validate_reading_session_fields(
                session_date=item["session_date"],
                pages_read=item.get("pages_read"),
                current_page=item.get("current_page"),
                duration_minutes=item.get("duration_minutes"),
                current_chapter=item.get("current_chapter"),
                notes=item.get("notes"),
            )
            for item in sessions
        ]

        with self._connection:
            existing = self._connection.execute(
                "SELECT id, status FROM user_books WHERE id = ? AND user_id = ?",
                (record_id, clean_user_id),
            ).fetchone()
            if existing is None:
                return 0

            self._connection.executemany(
                """
                INSERT INTO reading_sessions (
                    user_book_id, session_date, pages_read, current_page,
                    duration_minutes, current_chapter, notes
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        record_id,
                        valid_date,
                        valid_pages,
                        valid_current_page,
                        valid_duration,
                        valid_chapter,
                        valid_notes,
                    )
                    for (
                        valid_date,
                        valid_pages,
                        valid_current_page,
                        valid_duration,
                        valid_chapter,
                        valid_notes,
                    ) in validated_rows
                ],
            )
            if promote_to_read and str(existing["status"]) == "to_read":
                self._connection.execute(
                    "UPDATE user_books SET status = 'reading' WHERE id = ? AND user_id = ?",
                    (record_id, clean_user_id),
                )
        return len(validated_rows)

    def list_reading_sessions(
        self,
        user_id: str,
        record_id: int,
    ) -> tuple[list[ReadingSession], UserBook] | None:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(record_id):
            return None
        record = self.get_user_book_by_id(clean_user_id, record_id)
        if record is None:
            return None
        rows = self._connection.execute(
            f"{_READING_SESSION_SELECT} WHERE user_book_id = ? ORDER BY session_date DESC, id DESC",
            (record_id,),
        ).fetchall()
        return [_reading_session_from_row(row) for row in rows], record

    def delete_reading_session(
        self,
        user_id: str,
        record_id: int,
        session_id: int,
    ) -> bool:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(record_id) or not _is_positive_id(session_id):
            return False
        with self._connection:
            cursor = self._connection.execute(
                """
                DELETE FROM reading_sessions
                WHERE id = ?
                  AND user_book_id = ?
                  AND EXISTS (
                      SELECT 1
                      FROM user_books
                      WHERE user_books.id = reading_sessions.user_book_id
                        AND user_books.user_id = ?
                  )
                """,
                (session_id, record_id, clean_user_id),
            )
            return cursor.rowcount > 0

    def _load_user_row(self, user_row: sqlite3.Row | None) -> User | None:
        if user_row is None:
            return None
        oauth_rows = self._connection.execute(
            f"{_OAUTH_ACCOUNT_SELECT} WHERE user_id = ? ORDER BY provider ASC, id ASC",
            (str(user_row["id"]),),
        ).fetchall()
        return _user_from_row(user_row, oauth_rows)

    def get_user_by_id(self, user_id: str) -> User | None:
        try:
            clean_user_id = _validate_user_id(user_id)
        except ValueError:
            return None
        row = self._connection.execute(
            f"{_USER_SELECT} WHERE id = ?",
            (clean_user_id,),
        ).fetchone()
        return self._load_user_row(row)

    def get_user_by_email(self, email: str) -> User | None:
        clean_email = normalize_email(email)
        if clean_email is None:
            return None
        row = self._connection.execute(
            f"{_USER_SELECT} WHERE LOWER(email) = ?",
            (clean_email,),
        ).fetchone()
        return self._load_user_row(row)

    def get_user_by_username(self, username: str) -> User | None:
        try:
            clean_username = normalize_username(username)
        except ValueError:
            return None
        row = self._connection.execute(
            f"{_USER_SELECT} WHERE LOWER(username) = ?",
            (clean_username,),
        ).fetchone()
        return self._load_user_row(row)

    def get_user_auth_record_by_identifier(self, identifier: str) -> tuple[User, str | None] | None:
        if not isinstance(identifier, str) or not identifier.strip():
            return None
        cleaned = identifier.strip().lower()
        row = self._connection.execute(
            f"{_USER_SELECT} WHERE LOWER(username) = ? OR LOWER(email) = ? LIMIT 1",
            (cleaned, cleaned),
        ).fetchone()
        if row is None:
            return None
        user = self._load_user_row(row)
        if user is None:
            return None
        raw_hash = row["password_hash"]
        return user, (str(raw_hash) if raw_hash else None)

    def get_user_password_hash(self, user_id: str) -> str | None:
        try:
            clean_user_id = _validate_user_id(user_id)
        except ValueError:
            return None
        row = self._connection.execute(
            "SELECT password_hash FROM users WHERE id = ?",
            (clean_user_id,),
        ).fetchone()
        if row is None or not row["password_hash"]:
            return None
        return str(row["password_hash"])

    def create_user_with_password(
        self,
        *,
        user_id: str,
        username: str,
        password_hash: str,
        email: str | None = None,
        display_name: str | None = None,
        role: str | None = None,
        tier: str = "self_hosted",
        auto_promote_first_admin: bool = True,
    ) -> User:
        clean_user_id = _validate_user_id(user_id)
        clean_username = normalize_username(username)
        if not isinstance(password_hash, str) or not password_hash.strip():
            raise ValueError("password_hash must be a non-empty string.")
        clean_email = normalize_email(email)
        clean_display_name = normalize_display_name(display_name) or clean_username
        valid_tier = validate_user_tier(tier)

        with self._connection:
            existing_username = self._connection.execute(
                "SELECT id FROM users WHERE LOWER(username) = ?",
                (clean_username,),
            ).fetchone()
            if existing_username is not None:
                raise UsernameAlreadyExistsError(f"Username {clean_username!r} is already taken.")

            if clean_email is not None:
                existing_email = self._connection.execute(
                    "SELECT id FROM users WHERE LOWER(email) = ?",
                    (clean_email,),
                ).fetchone()
                if existing_email is not None:
                    raise EmailAlreadyExistsError("An account with this email already exists.")

            if role is not None:
                valid_role = validate_user_role(role)
            elif auto_promote_first_admin:
                has_existing_auth_user = (
                    self._connection.execute(
                        """
                        SELECT 1
                        FROM users
                        WHERE password_hash IS NOT NULL
                           OR EXISTS (
                               SELECT 1
                               FROM user_oauth_accounts uoa
                               WHERE uoa.user_id = users.id
                           )
                        LIMIT 1
                        """
                    ).fetchone()
                    is not None
                )
                valid_role = "user" if has_existing_auth_user else "admin"
            else:
                valid_role = "user"

            try:
                self._connection.execute(
                    """
                    INSERT INTO users (id, email, username, display_name, password_hash, role, tier)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        clean_user_id,
                        clean_email,
                        clean_username,
                        clean_display_name,
                        password_hash,
                        valid_role,
                        valid_tier,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                message = str(exc).lower()
                if "username" in message:
                    raise UsernameAlreadyExistsError(
                        f"Username {clean_username!r} is already taken."
                    ) from exc
                raise EmailAlreadyExistsError("An account with this email already exists.") from exc

        created = self.get_user_by_id(clean_user_id)
        if created is None:
            raise RuntimeError("Created user could not be loaded.")
        return created

    def update_user_password(
        self,
        user_id: str,
        password_hash: str,
        *,
        bump_token_version: bool = True,
    ) -> User | None:
        if not isinstance(password_hash, str) or not password_hash.strip():
            raise ValueError("password_hash must be a non-empty string.")
        try:
            clean_user_id = _validate_user_id(user_id)
        except ValueError:
            return None
        with self._connection:
            if bump_token_version:
                cursor = self._connection.execute(
                    "UPDATE users SET password_hash = ?, token_version = token_version + 1 "
                    "WHERE id = ?",
                    (password_hash, clean_user_id),
                )
            else:
                cursor = self._connection.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ?",
                    (password_hash, clean_user_id),
                )
            if cursor.rowcount == 0:
                return None
        return self.get_user_by_id(clean_user_id)

    def get_user_by_oauth(self, provider: str, provider_user_id: str) -> User | None:
        valid_provider = validate_oauth_provider(provider)
        try:
            clean_provider_user_id = _validate_provider_user_id(provider_user_id)
        except ValueError:
            return None
        link_row = self._connection.execute(
            """
            SELECT user_id
            FROM user_oauth_accounts
            WHERE provider = ? AND provider_user_id = ?
            """,
            (valid_provider, clean_provider_user_id),
        ).fetchone()
        if link_row is None:
            return None
        return self.get_user_by_id(str(link_row["user_id"]))

    def create_user_with_oauth(
        self,
        *,
        user_id: str,
        email: str | None,
        display_name: str | None,
        role: str = "user",
        tier: str = "free",
        provider: str,
        provider_user_id: str,
        provider_email: str | None = None,
    ) -> User:
        clean_user_id = _validate_user_id(user_id)
        clean_email = normalize_email(email)
        clean_display_name = normalize_display_name(display_name)
        valid_role = validate_user_role(role)
        valid_tier = validate_user_tier(tier)
        valid_provider = validate_oauth_provider(provider)
        clean_provider_user_id = _validate_provider_user_id(provider_user_id)
        clean_provider_email = normalize_email(provider_email)

        with self._connection:
            existing_link = self._connection.execute(
                """
                SELECT user_id
                FROM user_oauth_accounts
                WHERE provider = ? AND provider_user_id = ?
                """,
                (valid_provider, clean_provider_user_id),
            ).fetchone()
            if existing_link is not None:
                raise OAuthAccountConflictError(
                    f"This {valid_provider} account is already linked to an existing user."
                )

            if clean_email is not None:
                existing_email = self._connection.execute(
                    "SELECT id FROM users WHERE LOWER(email) = ?",
                    (clean_email,),
                ).fetchone()
                if existing_email is not None:
                    raise EmailAlreadyExistsError(
                        "An account with this verified email already exists."
                    )

            try:
                self._connection.execute(
                    """
                    INSERT INTO users (id, email, display_name, role, tier)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (clean_user_id, clean_email, clean_display_name, valid_role, valid_tier),
                )
                self._connection.execute(
                    """
                    INSERT INTO user_oauth_accounts (
                        user_id, provider, provider_user_id, provider_email
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (clean_user_id, valid_provider, clean_provider_user_id, clean_provider_email),
                )
            except sqlite3.IntegrityError as exc:
                message = str(exc).lower()
                if "users.email" in message:
                    raise EmailAlreadyExistsError(
                        "An account with this verified email already exists."
                    ) from exc
                raise OAuthAccountConflictError(
                    f"This {valid_provider} account is already linked to an existing user."
                ) from exc

        created = self.get_user_by_id(clean_user_id)
        if created is None:
            raise RuntimeError("Created user could not be loaded.")
        return created

    def sync_oauth_login(
        self,
        *,
        user_id: str,
        provider: str,
        provider_user_id: str,
        email: str | None = None,
        display_name: str | None = None,
        promote_to_admin: bool = False,
        sync_admin_role: bool = False,
        promote_to_pro: bool = False,
    ) -> User:
        clean_user_id = _validate_user_id(user_id)
        valid_provider = validate_oauth_provider(provider)
        clean_provider_user_id = _validate_provider_user_id(provider_user_id)
        clean_email = normalize_email(email)
        clean_display_name = normalize_display_name(display_name)

        with self._connection:
            row = self._connection.execute(
                f"{_USER_SELECT} WHERE id = ?",
                (clean_user_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"User {clean_user_id!r} not found.")

            if clean_email is not None:
                self._connection.execute(
                    """
                    UPDATE user_oauth_accounts
                    SET provider_email = ?
                    WHERE user_id = ? AND provider = ? AND provider_user_id = ?
                    """,
                    (clean_email, clean_user_id, valid_provider, clean_provider_user_id),
                )

            next_email = row["email"]
            if next_email is None and clean_email is not None:
                conflict = self._connection.execute(
                    "SELECT id FROM users WHERE LOWER(email) = ? AND id != ?",
                    (clean_email, clean_user_id),
                ).fetchone()
                if conflict is None:
                    next_email = clean_email

            next_display_name = row["display_name"] or clean_display_name
            if sync_admin_role:
                next_role = "admin" if promote_to_admin else "user"
            else:
                next_role = "admin" if promote_to_admin else str(row["role"])
            current_tier = str(row["tier"])
            next_tier = "pro" if promote_to_pro and current_tier == "free" else current_tier

            try:
                self._connection.execute(
                    """
                    UPDATE users
                    SET email = ?,
                        display_name = ?,
                        role = ?,
                        tier = ?
                    WHERE id = ?
                    """,
                    (next_email, next_display_name, next_role, next_tier, clean_user_id),
                )
            except sqlite3.IntegrityError:
                self._connection.execute(
                    """
                    UPDATE users
                    SET display_name = ?,
                        role = ?,
                        tier = ?
                    WHERE id = ?
                    """,
                    (next_display_name, next_role, next_tier, clean_user_id),
                )

        updated = self.get_user_by_id(clean_user_id)
        if updated is None:
            raise RuntimeError("Updated user could not be loaded.")
        return updated

    def link_oauth_account(
        self,
        *,
        user_id: str,
        provider: str,
        provider_user_id: str,
        provider_email: str | None = None,
    ) -> User:
        clean_user_id = _validate_user_id(user_id)
        valid_provider = validate_oauth_provider(provider)
        clean_provider_user_id = _validate_provider_user_id(provider_user_id)
        clean_provider_email = normalize_email(provider_email)

        with self._connection:
            user_row = self._connection.execute(
                "SELECT id FROM users WHERE id = ?",
                (clean_user_id,),
            ).fetchone()
            if user_row is None:
                raise ValueError(f"User {clean_user_id!r} not found.")

            existing_identity = self._connection.execute(
                """
                SELECT user_id
                FROM user_oauth_accounts
                WHERE provider = ? AND provider_user_id = ?
                """,
                (valid_provider, clean_provider_user_id),
            ).fetchone()
            if existing_identity is not None:
                if str(existing_identity["user_id"]) == clean_user_id:
                    if clean_provider_email is not None:
                        self._connection.execute(
                            """
                            UPDATE user_oauth_accounts
                            SET provider_email = ?
                            WHERE user_id = ? AND provider = ? AND provider_user_id = ?
                            """,
                            (
                                clean_provider_email,
                                clean_user_id,
                                valid_provider,
                                clean_provider_user_id,
                            ),
                        )
                else:
                    raise OAuthAccountConflictError(
                        f"This {valid_provider} account is already linked to another user."
                    )
            else:
                existing_provider = self._connection.execute(
                    """
                    SELECT provider_user_id
                    FROM user_oauth_accounts
                    WHERE user_id = ? AND provider = ?
                    """,
                    (clean_user_id, valid_provider),
                ).fetchone()
                if existing_provider is not None:
                    raise OAuthAccountConflictError(
                        f"A different {valid_provider} account is already linked to your profile."
                    )
                try:
                    self._connection.execute(
                        """
                        INSERT INTO user_oauth_accounts (
                            user_id, provider, provider_user_id, provider_email
                        )
                        VALUES (?, ?, ?, ?)
                        """,
                        (
                            clean_user_id,
                            valid_provider,
                            clean_provider_user_id,
                            clean_provider_email,
                        ),
                    )
                except sqlite3.IntegrityError as exc:
                    raise OAuthAccountConflictError(
                        f"This {valid_provider} account could not be linked because it conflicts "
                        "with an existing linked provider."
                    ) from exc

        updated = self.get_user_by_id(clean_user_id)
        if updated is None:
            raise RuntimeError("Linked user could not be loaded.")
        return updated

    def unlink_oauth_account(
        self,
        *,
        user_id: str,
        provider: str,
    ) -> User | None:
        clean_user_id = _validate_user_id(user_id)
        valid_provider = validate_oauth_provider(provider)

        with self._connection:
            user_row = self._connection.execute(
                "SELECT id, password_hash FROM users WHERE id = ?",
                (clean_user_id,),
            ).fetchone()
            if user_row is None:
                return None

            linked_rows = self._connection.execute(
                "SELECT provider FROM user_oauth_accounts WHERE user_id = ?",
                (clean_user_id,),
            ).fetchall()
            linked_providers = [str(r["provider"]) for r in linked_rows]
            if valid_provider not in linked_providers:
                return None

            if len(linked_providers) <= 1 and not user_row["password_hash"]:
                raise LastAuthMethodError("Cannot unlink your only remaining sign-in method.")

            self._connection.execute(
                "DELETE FROM user_oauth_accounts WHERE user_id = ? AND provider = ?",
                (clean_user_id, valid_provider),
            )

        return self.get_user_by_id(clean_user_id)

    def update_user_role(self, user_id: str, role: str) -> User | None:
        valid_role = validate_user_role(role)
        try:
            clean_user_id = _validate_user_id(user_id)
        except ValueError:
            return None
        with self._connection:
            cursor = self._connection.execute(
                "UPDATE users SET role = ? WHERE id = ?",
                (valid_role, clean_user_id),
            )
            if cursor.rowcount == 0:
                return None
        return self.get_user_by_id(clean_user_id)

    def update_user_tier(self, user_id: str, tier: str) -> User | None:
        valid_tier = validate_user_tier(tier)
        try:
            clean_user_id = _validate_user_id(user_id)
        except ValueError:
            return None
        with self._connection:
            cursor = self._connection.execute(
                "UPDATE users SET tier = ? WHERE id = ?",
                (valid_tier, clean_user_id),
            )
            if cursor.rowcount == 0:
                return None
        return self.get_user_by_id(clean_user_id)

    def increment_user_token_version(self, user_id: str) -> User | None:
        try:
            clean_user_id = _validate_user_id(user_id)
        except ValueError:
            return None
        with self._connection:
            cursor = self._connection.execute(
                "UPDATE users SET token_version = token_version + 1 WHERE id = ?",
                (clean_user_id,),
            )
            if cursor.rowcount == 0:
                return None
        return self.get_user_by_id(clean_user_id)

    def update_user_profile(
        self,
        user_id: str,
        *,
        display_name: str | None,
    ) -> User | None:
        clean_user_id = _validate_user_id(user_id)
        clean_display_name = normalize_display_name(display_name)
        with self._connection:
            cursor = self._connection.execute(
                "UPDATE users SET display_name = ? WHERE id = ?",
                (clean_display_name, clean_user_id),
            )
            if cursor.rowcount == 0:
                return None
        return self.get_user_by_id(clean_user_id)

    def list_reading_goals(self, user_id: str) -> list[ReadingGoal]:
        clean_user_id = _validate_user_id(user_id)
        rows = self._connection.execute(
            f"{_READING_GOAL_SELECT} WHERE user_id = ? ORDER BY year DESC",
            (clean_user_id,),
        ).fetchall()
        return [_reading_goal_from_row(row) for row in rows]

    def get_reading_goal(self, user_id: str, year: int) -> ReadingGoal | None:
        clean_user_id = _validate_user_id(user_id)
        valid_year = validate_goal_year(year)
        row = self._connection.execute(
            f"{_READING_GOAL_SELECT} WHERE user_id = ? AND year = ?",
            (clean_user_id, valid_year),
        ).fetchone()
        return _reading_goal_from_row(row) if row is not None else None

    def upsert_reading_goal(
        self,
        user_id: str,
        year: int,
        *,
        target_books: int | None = None,
        target_pages: int | None = None,
        target_listening_minutes: int | None = None,
    ) -> ReadingGoal | None:
        clean_user_id = _validate_user_id(user_id)
        valid_year, valid_books, valid_pages, valid_listening = validate_reading_goal_fields(
            year=year,
            target_books=target_books,
            target_pages=target_pages,
            target_listening_minutes=target_listening_minutes,
        )
        with self._connection:
            if valid_books is None and valid_pages is None and valid_listening is None:
                self._connection.execute(
                    "DELETE FROM reading_goals WHERE user_id = ? AND year = ?",
                    (clean_user_id, valid_year),
                )
                return None

            self._ensure_user(clean_user_id)
            self._connection.execute(
                """
                INSERT INTO reading_goals (
                    user_id, year, target_books, target_pages, target_listening_minutes
                )
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(user_id, year) DO UPDATE SET
                    target_books = excluded.target_books,
                    target_pages = excluded.target_pages,
                    target_listening_minutes = excluded.target_listening_minutes,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (clean_user_id, valid_year, valid_books, valid_pages, valid_listening),
            )
        return self.get_reading_goal(clean_user_id, valid_year)

    def delete_reading_goal(self, user_id: str, year: int) -> bool:
        clean_user_id = _validate_user_id(user_id)
        valid_year = validate_goal_year(year)
        with self._connection:
            cursor = self._connection.execute(
                "DELETE FROM reading_goals WHERE user_id = ? AND year = ?",
                (clean_user_id, valid_year),
            )
            return cursor.rowcount > 0

    def list_shelves(self, user_id: str) -> list[Shelf]:
        clean_user_id = _validate_user_id(user_id)
        rows = self._connection.execute(
            """
            SELECT us.id,
                   us.user_id,
                   us.name,
                   us.slug,
                   us.color,
                   us.created_at,
                   COUNT(ubs.user_book_id) AS book_count
            FROM user_shelves us
            LEFT JOIN user_book_shelves ubs ON ubs.shelf_id = us.id
            WHERE us.user_id = ?
            GROUP BY us.id
            ORDER BY us.name COLLATE NOCASE ASC, us.id ASC
            """,
            (clean_user_id,),
        ).fetchall()
        return [_shelf_from_row(row) for row in rows]

    def create_shelf(
        self,
        user_id: str,
        *,
        name: str,
        color: str | None = None,
    ) -> Shelf:
        clean_user_id = _validate_user_id(user_id)
        valid_name = validate_shelf_name(name)
        slug = slugify_shelf_name(valid_name)
        valid_color = validate_shelf_color(color)

        with self._connection:
            self._ensure_user(clean_user_id)
            count_row = self._connection.execute(
                "SELECT COUNT(*) AS cnt FROM user_shelves WHERE user_id = ?",
                (clean_user_id,),
            ).fetchone()
            if count_row is not None and int(count_row["cnt"]) >= MAX_SHELVES_PER_USER:
                raise ValueError(
                    f"Maximum of {MAX_SHELVES_PER_USER} custom shelves per user reached."
                )
            try:
                cursor = self._connection.execute(
                    """
                    INSERT INTO user_shelves (user_id, name, slug, color)
                    VALUES (?, ?, ?, ?)
                    """,
                    (clean_user_id, valid_name, slug, valid_color),
                )
            except sqlite3.IntegrityError as exc:
                raise ShelfAlreadyExistsError(
                    f"A shelf named {valid_name!r} already exists."
                ) from exc
            shelf_id = cursor.lastrowid
            if shelf_id is None:
                raise sqlite3.IntegrityError("Shelf insert did not return a row ID.")
            row = self._connection.execute(
                """
                SELECT id, user_id, name, slug, color, created_at, 0 AS book_count
                FROM user_shelves
                WHERE id = ?
                """,
                (int(shelf_id),),
            ).fetchone()
        if row is None:
            raise RuntimeError("Created shelf could not be reloaded.")
        return _shelf_from_row(row)

    def update_shelf(
        self,
        user_id: str,
        shelf_id: int,
        *,
        name: str | _UnsetType = UNSET,
        color: str | None | _UnsetType = UNSET,
    ) -> Shelf | None:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(shelf_id):
            return None

        updates: dict[str, Any] = {}
        if not isinstance(name, _UnsetType):
            valid_name = validate_shelf_name(name)
            updates["name"] = valid_name
            updates["slug"] = slugify_shelf_name(valid_name)
        if not isinstance(color, _UnsetType):
            updates["color"] = validate_shelf_color(color)

        with self._connection:
            existing = self._connection.execute(
                "SELECT id FROM user_shelves WHERE user_id = ? AND id = ?",
                (clean_user_id, shelf_id),
            ).fetchone()
            if existing is None:
                return None

            if updates:
                assignments = ", ".join(f"{col} = ?" for col in updates)
                try:
                    self._connection.execute(
                        f"UPDATE user_shelves SET {assignments} WHERE user_id = ? AND id = ?",
                        tuple([*updates.values(), clean_user_id, shelf_id]),
                    )
                except sqlite3.IntegrityError as exc:
                    raise ShelfAlreadyExistsError(
                        "Another shelf with that name already exists."
                    ) from exc

            row = self._connection.execute(
                """
                SELECT us.id,
                       us.user_id,
                       us.name,
                       us.slug,
                       us.color,
                       us.created_at,
                       COUNT(ubs.user_book_id) AS book_count
                FROM user_shelves us
                LEFT JOIN user_book_shelves ubs ON ubs.shelf_id = us.id
                WHERE us.user_id = ? AND us.id = ?
                GROUP BY us.id
                """,
                (clean_user_id, shelf_id),
            ).fetchone()
        return _shelf_from_row(row) if row is not None else None

    def delete_shelf(self, user_id: str, shelf_id: int) -> bool:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(shelf_id):
            return False
        with self._connection:
            cursor = self._connection.execute(
                "DELETE FROM user_shelves WHERE user_id = ? AND id = ?",
                (clean_user_id, shelf_id),
            )
            return cursor.rowcount > 0

    def set_user_book_shelves(
        self,
        user_id: str,
        record_id: int,
        shelf_ids: Sequence[int],
    ) -> UserBook | None:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(record_id):
            return None

        unique_ids: list[int] = []
        seen: set[int] = set()
        for raw_id in shelf_ids:
            if not _is_positive_id(raw_id):
                raise ValueError(f"Invalid shelf ID: {raw_id!r}.")
            if raw_id not in seen:
                seen.add(raw_id)
                unique_ids.append(raw_id)
        if len(unique_ids) > MAX_SHELVES_PER_BOOK:
            raise ValueError(f"A book can belong to at most {MAX_SHELVES_PER_BOOK} shelves.")

        with self._connection:
            owner = self._connection.execute(
                "SELECT id FROM user_books WHERE user_id = ? AND id = ?",
                (clean_user_id, record_id),
            ).fetchone()
            if owner is None:
                return None

            if unique_ids:
                placeholders = ", ".join("?" for _ in unique_ids)
                owned_rows = self._connection.execute(
                    f"SELECT id FROM user_shelves WHERE user_id = ? AND id IN ({placeholders})",
                    tuple([clean_user_id, *unique_ids]),
                ).fetchall()
                owned_ids = {int(row["id"]) for row in owned_rows}
                missing = [sid for sid in unique_ids if sid not in owned_ids]
                if missing:
                    raise ValueError(f"Unknown shelf ID(s): {missing}.")

            self._connection.execute(
                "DELETE FROM user_book_shelves WHERE user_book_id = ?",
                (record_id,),
            )
            if unique_ids:
                self._connection.executemany(
                    "INSERT INTO user_book_shelves (user_book_id, shelf_id) VALUES (?, ?)",
                    [(record_id, sid) for sid in unique_ids],
                )
        return self.get_user_book_by_id(clean_user_id, record_id)

    def list_book_quotes(
        self,
        user_id: str,
        record_id: int,
    ) -> list[BookQuote] | None:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(record_id):
            return None
        owner = self._connection.execute(
            "SELECT id FROM user_books WHERE user_id = ? AND id = ?",
            (clean_user_id, record_id),
        ).fetchone()
        if owner is None:
            return None
        rows = self._connection.execute(
            f"{_BOOK_QUOTE_SELECT} WHERE user_book_id = ? ORDER BY id DESC",
            (record_id,),
        ).fetchall()
        return [_book_quote_from_row(row) for row in rows]

    def add_book_quote(
        self,
        user_id: str,
        record_id: int,
        *,
        quote_text: str,
        page_number: int | None = None,
        chapter: str | None = None,
        note: str | None = None,
    ) -> BookQuote | None:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(record_id):
            return None
        valid_text, valid_page, valid_chapter, valid_note = validate_book_quote_fields(
            quote_text=quote_text,
            page_number=page_number,
            chapter=chapter,
            note=note,
        )
        with self._connection:
            owner = self._connection.execute(
                "SELECT id FROM user_books WHERE user_id = ? AND id = ?",
                (clean_user_id, record_id),
            ).fetchone()
            if owner is None:
                return None
            cursor = self._connection.execute(
                """
                INSERT INTO book_quotes (user_book_id, quote_text, page_number, chapter, note)
                VALUES (?, ?, ?, ?, ?)
                """,
                (record_id, valid_text, valid_page, valid_chapter, valid_note),
            )
            quote_id = cursor.lastrowid
            if quote_id is None:
                raise sqlite3.IntegrityError("Quote insert did not return a row ID.")
            row = self._connection.execute(
                f"{_BOOK_QUOTE_SELECT} WHERE id = ?",
                (int(quote_id),),
            ).fetchone()
        if row is None:
            raise RuntimeError("Saved quote could not be reloaded.")
        return _book_quote_from_row(row)

    def add_book_quotes_bulk(
        self,
        user_id: str,
        record_id: int,
        quotes: Sequence[Mapping[str, Any]],
    ) -> int:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(record_id) or not quotes:
            return 0
        validated_rows: list[tuple[int, str, int | None, str | None, str | None]] = []
        for item in quotes:
            valid_text, valid_page, valid_chapter, valid_note = validate_book_quote_fields(
                quote_text=item["quote_text"],
                page_number=item.get("page_number"),
                chapter=item.get("chapter"),
                note=item.get("note"),
            )
            validated_rows.append((record_id, valid_text, valid_page, valid_chapter, valid_note))
        with self._connection:
            owner = self._connection.execute(
                "SELECT id FROM user_books WHERE user_id = ? AND id = ?",
                (clean_user_id, record_id),
            ).fetchone()
            if owner is None:
                return 0
            self._connection.executemany(
                """
                INSERT INTO book_quotes (user_book_id, quote_text, page_number, chapter, note)
                VALUES (?, ?, ?, ?, ?)
                """,
                validated_rows,
            )
        return len(validated_rows)

    def delete_book_quote(
        self,
        user_id: str,
        record_id: int,
        quote_id: int,
    ) -> bool:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(record_id) or not _is_positive_id(quote_id):
            return False
        with self._connection:
            cursor = self._connection.execute(
                """
                DELETE FROM book_quotes
                WHERE id = ?
                  AND user_book_id = ?
                  AND EXISTS (
                      SELECT 1 FROM user_books ub
                      WHERE ub.id = book_quotes.user_book_id
                        AND ub.user_id = ?
                  )
                """,
                (quote_id, record_id, clean_user_id),
            )
            return cursor.rowcount > 0

    def export_user_data(self, user_id: str) -> UserDataExport | None:
        clean_user_id = _validate_user_id(user_id)
        user = self.get_user_by_id(clean_user_id)
        if user is None:
            return None

        records = self.list_user_books(clean_user_id)
        session_rows = self._connection.execute(
            """
            SELECT rs.id,
                   rs.user_book_id,
                   rs.session_date,
                   rs.pages_read,
                   rs.current_page,
                   rs.duration_minutes,
                   rs.current_chapter,
                   rs.notes,
                   rs.created_at
            FROM reading_sessions rs
            JOIN user_books ub ON ub.id = rs.user_book_id
            WHERE ub.user_id = ?
            ORDER BY rs.session_date DESC, rs.id DESC
            """,
            (clean_user_id,),
        ).fetchall()
        sessions_by_record: dict[int, list[ReadingSession]] = {}
        for row in session_rows:
            session = _reading_session_from_row(row)
            sessions_by_record.setdefault(session.user_book_id, []).append(session)

        override_rows = self._connection.execute(
            f"{_EDITION_OVERRIDE_SELECT} WHERE user_id = ? ORDER BY book_id ASC",
            (clean_user_id,),
        ).fetchall()
        overrides = tuple(_edition_override_from_row(row) for row in override_rows)
        goals = tuple(self.list_reading_goals(clean_user_id))
        shelves = tuple(self.list_shelves(clean_user_id))
        quote_rows = self._connection.execute(
            """
            SELECT bq.id,
                   bq.user_book_id,
                   bq.quote_text,
                   bq.page_number,
                   bq.chapter,
                   bq.note,
                   bq.created_at
            FROM book_quotes bq
            JOIN user_books ub ON ub.id = bq.user_book_id
            WHERE ub.user_id = ?
            ORDER BY bq.id DESC
            """,
            (clean_user_id,),
        ).fetchall()
        quotes_by_record: dict[int, list[BookQuote]] = {}
        for row in quote_rows:
            quote = _book_quote_from_row(row)
            quotes_by_record.setdefault(quote.user_book_id, []).append(quote)

        book_entries = tuple(
            UserBookExportEntry(
                record=record,
                sessions=tuple(sessions_by_record.get(record.id, ())),
                quotes=tuple(quotes_by_record.get(record.id, ())),
            )
            for record in records
        )
        return UserDataExport(
            exported_at=datetime.now(UTC).isoformat(),
            schema_version="1.0",
            user=user,
            books=book_entries,
            edition_overrides=overrides,
            reading_goals=goals,
            shelves=shelves,
        )

    def delete_user_account(self, user_id: str) -> bool:
        clean_user_id = _validate_user_id(user_id)
        with self._connection:
            existing = self._connection.execute(
                "SELECT id FROM users WHERE id = ?",
                (clean_user_id,),
            ).fetchone()
            if existing is None:
                return False

            private_books = self._connection.execute(
                """
                SELECT id, work_id
                FROM books_catalog
                WHERE isbn IS NULL AND created_by_user_id = ?
                """,
                (clean_user_id,),
            ).fetchall()

            cursor = self._connection.execute(
                "DELETE FROM users WHERE id = ?",
                (clean_user_id,),
            )
            if cursor.rowcount == 0:
                return False

            candidate_work_ids: set[int] = set()
            for book_row in private_books:
                book_id = int(book_row["id"])
                self._connection.execute(
                    """
                    DELETE FROM books_catalog
                    WHERE id = ?
                      AND isbn IS NULL
                      AND NOT EXISTS (SELECT 1 FROM user_books WHERE book_id = ?)
                    """,
                    (book_id, book_id),
                )
                if book_row["work_id"] is not None:
                    candidate_work_ids.add(int(book_row["work_id"]))

            for work_id in candidate_work_ids:
                self._connection.execute(
                    """
                    DELETE FROM works
                    WHERE id = ?
                      AND NOT EXISTS (SELECT 1 FROM books_catalog WHERE work_id = ?)
                    """,
                    (work_id, work_id),
                )
        return True


class CachedBookProvider(BookProvider):
    def __init__(self, source: BookProvider, repository: BookRepository) -> None:
        self._source = source
        self._repository = repository

    def get_by_isbn(self, isbn: str) -> Book | None:
        if not validate_isbn(isbn):
            return None

        cleaned_isbn = clean_isbn(isbn)
        canonical_isbn = to_isbn13(cleaned_isbn)
        cached_book = self._repository.get_book_by_isbn(canonical_isbn)
        if cached_book is not None:
            return cached_book

        book = self._source.get_by_isbn(cleaned_isbn)
        if book is None:
            return None
        if (
            book.isbn is None
            or not validate_isbn(book.isbn)
            or to_isbn13(book.isbn) != canonical_isbn
        ):
            raise ValueError("Book provider returned a book with a mismatched ISBN.")

        self._repository.save_book(book)
        cached_book = self._repository.get_book_by_isbn(canonical_isbn)
        if cached_book is None:
            raise RuntimeError("Saved book could not be read from the catalog.")
        return cached_book
