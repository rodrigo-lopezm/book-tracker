from __future__ import annotations

import json
import threading
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Self

from src.core.analytics import AnalyticsEntry, AnalyticsSession
from src.core.errors import (
    ConfigurationError,
    EmailAlreadyExistsError,
    LastAuthMethodError,
    OAuthAccountConflictError,
    ShelfAlreadyExistsError,
    UsernameAlreadyExistsError,
)
from src.core.interfaces import DEFAULT_PAGE_LIMIT, UNSET, _UnsetType
from src.core.models import (
    Book,
    BookQuote,
    EditionOverride,
    LiteraryForm,
    ReadingGoal,
    ReadingSession,
    Shelf,
    User,
    UserBook,
    UserBookExportEntry,
    UserDataExport,
    Work,
    WorkRanking,
)
from src.core.normalizers import (
    build_work_match_key,
    normalize_authors,
    normalize_genre_filter,
    normalize_language,
    normalize_publish_date,
    normalize_title,
    normalize_work_key,
)
from src.core.utils import to_isbn13, validate_isbn
from src.core.validators import (
    MAX_SHELVES_PER_BOOK,
    MAX_SHELVES_PER_USER,
    normalize_display_name,
    normalize_email,
    normalize_username,
    slugify_shelf_name,
    validate_book_format,
    validate_book_quote_fields,
    validate_goal_year,
    validate_literary_form,
    validate_oauth_provider,
    validate_rating,
    validate_reading_goal_fields,
    validate_reading_session_fields,
    validate_reading_status,
    validate_shelf_color,
    validate_shelf_name,
    validate_user_role,
    validate_user_tier,
)
from src.infrastructure.database import (
    _ANALYTICS_ENTRY_SELECT,
    _ANALYTICS_SESSION_SELECT,
    _BOOK_FORMAT_SQL_VALUES,
    _BOOK_QUOTE_SELECT,
    _BOOK_SELECT,
    _CATALOG_SOURCE_SQL_VALUES,
    _EDITION_OVERRIDE_SELECT,
    _LITERARY_FORM_SQL_VALUES,
    _OAUTH_ACCOUNT_SELECT,
    _OAUTH_PROVIDER_SQL_VALUES,
    _READING_GOAL_SELECT,
    _READING_SESSION_SELECT,
    _SHELF_COLOR_SQL_VALUES,
    _USER_BOOK_EDITION_SELECT,
    _USER_ROLE_SQL_VALUES,
    _USER_SELECT,
    _WORK_SELECT,
    _analytics_entry_from_row,
    _analytics_session_from_row,
    _book_from_row,
    _book_quote_from_row,
    _build_merged_override_fields,
    _decode_authors,
    _decode_genres,
    _earliest_publish_date,
    _edition_override_from_row,
    _escape_like_pattern,
    _extract_isbn_search_terms,
    _is_positive_id,
    _merge_genres,
    _reading_goal_from_row,
    _reading_session_from_row,
    _row_get,
    _shelf_from_row,
    _user_book_from_row,
    _user_from_row,
    _validate_book_edition_patch_fields,
    _validate_book_fields,
    _validate_pagination,
    _validate_provider_user_id,
    _validate_user_book_fields,
    _validate_user_book_patch_fields,
    _validate_user_id,
    _work_from_row,
)

try:
    import psycopg as _psycopg_module
    from psycopg.rows import dict_row as _psycopg_dict_row

    _PSYCOPG_IMPORT_ERROR: ImportError | None = None
except ImportError as _exc:
    _psycopg_module = None  # type: ignore[assignment]
    _psycopg_dict_row = None  # type: ignore[assignment]
    _PSYCOPG_IMPORT_ERROR = _exc

psycopg: Any = _psycopg_module
dict_row: Any = _psycopg_dict_row


def _unique_violation_exceptions() -> tuple[type[BaseException], ...]:
    if psycopg is None:
        return ()
    errors_mod = getattr(psycopg, "errors", None)
    unique_violation = getattr(errors_mod, "UniqueViolation", None)
    if isinstance(unique_violation, type) and issubclass(unique_violation, BaseException):
        return (unique_violation,)
    return ()


def _connect_postgres(dsn: str) -> Any:
    if psycopg is None:
        raise ConfigurationError(
            "PostgreSQL support requires a working psycopg/libpq installation. "
            f"Use SQLite (unset DATABASE_URL) for local self-hosting, or ensure libpq is "
            f"available. Original error: {_PSYCOPG_IMPORT_ERROR}"
        )
    return psycopg.connect(
        dsn,
        row_factory=dict_row,
        autocommit=True,
        connect_timeout=10,
    )


_INITIALIZED_POSTGRES_DSNS: set[str] = set()
_INITIALIZED_POSTGRES_DSNS_LOCK = threading.Lock()


def _reset_initialized_dsns() -> None:
    with _INITIALIZED_POSTGRES_DSNS_LOCK:
        _INITIALIZED_POSTGRES_DSNS.clear()


_POSTGRES_SCHEMA_STATEMENTS: tuple[str, ...] = (
    "SELECT pg_advisory_xact_lock(714829301)",
    f"""
    CREATE TABLE IF NOT EXISTS users (
        id TEXT PRIMARY KEY,
        email TEXT UNIQUE,
        username TEXT,
        display_name TEXT,
        password_hash TEXT,
        role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ({_USER_ROLE_SQL_VALUES})),
        tier TEXT NOT NULL DEFAULT 'self_hosted' CHECK (tier IN ('free', 'pro', 'self_hosted')),
        token_version INTEGER NOT NULL DEFAULT 1 CHECK (token_version >= 1),
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS username TEXT",
    (
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_lower "
        "ON users (LOWER(username)) WHERE username IS NOT NULL"
    ),
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS display_name TEXT",
    (
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS role TEXT NOT NULL DEFAULT 'user' "
        f"CHECK (role IN ({_USER_ROLE_SQL_VALUES}))"
    ),
    (
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS token_version INTEGER NOT NULL DEFAULT 1 "
        "CHECK (token_version >= 1)"
    ),
    f"""
    CREATE TABLE IF NOT EXISTS user_oauth_accounts (
        id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
        user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        provider TEXT NOT NULL CHECK (provider IN ({_OAUTH_PROVIDER_SQL_VALUES})),
        provider_user_id TEXT NOT NULL CHECK (LENGTH(BTRIM(provider_user_id)) > 0),
        provider_email TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(provider, provider_user_id),
        UNIQUE(user_id, provider)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_user_oauth_accounts_user_id ON user_oauth_accounts(user_id)",
    f"""
    CREATE TABLE IF NOT EXISTS works (
        id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
        external_key TEXT UNIQUE,
        match_key TEXT NOT NULL DEFAULT '',
        canonical_title TEXT NOT NULL,
        authors JSONB NOT NULL DEFAULT '[]'::jsonb,
        genres JSONB NOT NULL DEFAULT '[]'::jsonb,
        first_publish_date TEXT,
        literary_form TEXT CHECK (
            literary_form IS NULL OR literary_form IN ({_LITERARY_FORM_SQL_VALUES})
        ),
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    (
        "ALTER TABLE works ADD COLUMN IF NOT EXISTS literary_form TEXT CHECK ("
        f"literary_form IS NULL OR literary_form IN ({_LITERARY_FORM_SQL_VALUES})"
        ")"
    ),
    "CREATE INDEX IF NOT EXISTS idx_works_match_key ON works(match_key)",
    f"""
    CREATE TABLE IF NOT EXISTS books_catalog (
        id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
        isbn TEXT UNIQUE CHECK (isbn IS NULL OR LENGTH(BTRIM(isbn)) > 0),
        work_id INTEGER REFERENCES works(id),
        title TEXT NOT NULL,
        authors JSONB NOT NULL DEFAULT '[]'::jsonb,
        genres JSONB,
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
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "ALTER TABLE books_catalog ALTER COLUMN isbn DROP NOT NULL",
    (
        "ALTER TABLE books_catalog ADD COLUMN IF NOT EXISTS format TEXT CHECK ("
        f"format IS NULL OR format IN ({_BOOK_FORMAT_SQL_VALUES})"
        ")"
    ),
    (
        "ALTER TABLE books_catalog ADD COLUMN IF NOT EXISTS page_count INTEGER CHECK ("
        "page_count IS NULL OR page_count > 0"
        ")"
    ),
    (
        "ALTER TABLE books_catalog ADD COLUMN IF NOT EXISTS duration_minutes INTEGER CHECK ("
        "duration_minutes IS NULL OR duration_minutes > 0"
        ")"
    ),
    (
        "ALTER TABLE books_catalog ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'manual' "
        f"CHECK (source IN ({_CATALOG_SOURCE_SQL_VALUES}))"
    ),
    (
        "ALTER TABLE books_catalog ADD COLUMN IF NOT EXISTS created_by_user_id TEXT "
        "REFERENCES users(id) ON DELETE SET NULL"
    ),
    f"""
    DO $$
    DECLARE
        legacy_constraint TEXT;
        has_nonblank_isbn_check BOOLEAN;
        has_lowercase_format_check BOOLEAN;
    BEGIN
        UPDATE books_catalog
        SET isbn = NULL
        WHERE isbn IS NOT NULL AND LENGTH(BTRIM(isbn)) = 0;

        SELECT EXISTS (
            SELECT 1
            FROM pg_constraint
            WHERE conrelid = 'books_catalog'::regclass
              AND contype = 'c'
              AND pg_get_constraintdef(oid) ILIKE '%isbn%'
              AND pg_get_constraintdef(oid) ILIKE '%btrim%'
        )
        INTO has_nonblank_isbn_check;

        IF NOT has_nonblank_isbn_check THEN
            ALTER TABLE books_catalog
            ADD CONSTRAINT books_catalog_isbn_nonblank_check
            CHECK (isbn IS NULL OR LENGTH(BTRIM(isbn)) > 0);
        END IF;

        FOR legacy_constraint IN
            SELECT conname
            FROM pg_constraint
            WHERE conrelid = 'books_catalog'::regclass
              AND contype = 'c'
              AND pg_get_constraintdef(oid) ILIKE '%format%'
              AND pg_get_constraintdef(oid) NOT LIKE '%''paperback''%'
        LOOP
            EXECUTE format('ALTER TABLE books_catalog DROP CONSTRAINT %I', legacy_constraint);
        END LOOP;

        UPDATE books_catalog
        SET format = CASE
            WHEN LENGTH(BTRIM(format)) = 0 THEN NULL
            WHEN LOWER(BTRIM(format)) = 'paperback' THEN 'paperback'
            WHEN LOWER(BTRIM(format)) = 'hardcover' THEN 'hardcover'
            WHEN LOWER(BTRIM(format)) IN ('ebook', 'e-book', 'e book') THEN 'ebook'
            WHEN LOWER(BTRIM(format)) IN ('audiobook', 'audio book') THEN 'audiobook'
            WHEN LOWER(BTRIM(format)) = 'other' THEN 'other'
            ELSE 'other'
        END
        WHERE format IS NOT NULL
          AND format NOT IN ({_BOOK_FORMAT_SQL_VALUES});

        SELECT EXISTS (
            SELECT 1
            FROM pg_constraint
            WHERE conrelid = 'books_catalog'::regclass
              AND contype = 'c'
              AND pg_get_constraintdef(oid) ILIKE '%format%'
              AND pg_get_constraintdef(oid) LIKE '%''paperback''%'
        )
        INTO has_lowercase_format_check;

        IF NOT has_lowercase_format_check THEN
            ALTER TABLE books_catalog
            ADD CONSTRAINT books_catalog_format_check
            CHECK (format IS NULL OR format IN ({_BOOK_FORMAT_SQL_VALUES}));
        END IF;

        IF EXISTS (
            SELECT 1
            FROM pg_attribute
            WHERE attrelid = 'books_catalog'::regclass
              AND attname = 'literary_form'
              AND NOT attisdropped
        ) THEN
            EXECUTE $mig$
                UPDATE works w
                SET literary_form = src.canonical_form
                FROM (
                    SELECT DISTINCT ON (bc.work_id)
                           bc.work_id,
                           CASE LOWER(
                               REGEXP_REPLACE(
                                   BTRIM(bc.literary_form, ' ,;:'),
                                   '[-_\\s]+',
                                   ' ',
                                   'g'
                               )
                           )
                               WHEN 'novel' THEN 'novel'
                               WHEN 'short stories' THEN 'short_stories'
                               WHEN 'short story' THEN 'short_stories'
                               WHEN 'novella' THEN 'short_stories'
                               WHEN 'novellas' THEN 'short_stories'
                               WHEN 'poetry' THEN 'poetry'
                               WHEN 'poem' THEN 'poetry'
                               WHEN 'poems' THEN 'poetry'
                               WHEN 'verse' THEN 'poetry'
                               WHEN 'essay' THEN 'essay'
                               WHEN 'essays' THEN 'essay'
                               WHEN 'drama' THEN 'drama'
                               WHEN 'play' THEN 'drama'
                               WHEN 'plays' THEN 'drama'
                               WHEN 'theatre' THEN 'drama'
                               WHEN 'theater' THEN 'drama'
                               WHEN 'graphic novel' THEN 'graphic_novel'
                               WHEN 'graphic novels' THEN 'graphic_novel'
                               WHEN 'comic' THEN 'graphic_novel'
                               WHEN 'comics' THEN 'graphic_novel'
                               WHEN 'manga' THEN 'graphic_novel'
                               WHEN 'biography' THEN 'biography'
                               WHEN 'autobiography' THEN 'biography'
                               WHEN 'memoir' THEN 'biography'
                               WHEN 'memoirs' THEN 'biography'
                               WHEN 'non fiction' THEN 'non_fiction'
                               WHEN 'nonfiction' THEN 'non_fiction'
                               WHEN 'other' THEN 'other'
                               ELSE NULL
                           END AS canonical_form
                    FROM books_catalog bc
                    WHERE bc.work_id IS NOT NULL
                      AND bc.literary_form IS NOT NULL
                      AND LENGTH(BTRIM(bc.literary_form)) > 0
                    ORDER BY bc.work_id, bc.id ASC
                ) AS src
                WHERE w.id = src.work_id
                  AND w.literary_form IS NULL
                  AND src.canonical_form IS NOT NULL
            $mig$;
            ALTER TABLE books_catalog DROP COLUMN literary_form;
        END IF;
    END $$;
    """,
    "CREATE INDEX IF NOT EXISTS idx_books_catalog_work_id ON books_catalog(work_id)",
    (
        "CREATE INDEX IF NOT EXISTS idx_books_catalog_created_by_user_id "
        "ON books_catalog(created_by_user_id)"
    ),
    (
        "CREATE INDEX IF NOT EXISTS idx_books_catalog_title_fts "
        "ON books_catalog USING GIN (to_tsvector('simple', title))"
    ),
    """
    CREATE TABLE IF NOT EXISTS user_books (
        id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
        user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        book_id INTEGER NOT NULL REFERENCES books_catalog(id) ON DELETE RESTRICT,
        status TEXT NOT NULL DEFAULT 'to_read',
        rating INTEGER CHECK (rating IS NULL OR (rating BETWEEN 0 AND 10)),
        rereads INTEGER NOT NULL DEFAULT 0 CHECK (rereads >= 0),
        notes TEXT,
        read_date TEXT,
        lent_to TEXT,
        lent_date TEXT CHECK (lent_date IS NULL OR LENGTH(BTRIM(lent_date)) = 10),
        UNIQUE(user_id, book_id)
    )
    """,
    "ALTER TABLE user_books ADD COLUMN IF NOT EXISTS lent_to TEXT",
    (
        "ALTER TABLE user_books ADD COLUMN IF NOT EXISTS lent_date TEXT "
        "CHECK (lent_date IS NULL OR LENGTH(BTRIM(lent_date)) = 10)"
    ),
    (
        "CREATE INDEX IF NOT EXISTS idx_user_books_lent_to "
        "ON user_books(user_id) WHERE lent_to IS NOT NULL"
    ),
    """
    DO $$
    DECLARE
        legacy_constraint TEXT;
        has_user_fk BOOLEAN;
        has_book_restrict_fk BOOLEAN;
        has_ten_point_check BOOLEAN;
    BEGIN
        UPDATE user_books
        SET user_id = BTRIM(user_id)
        WHERE user_id <> BTRIM(user_id);

        INSERT INTO users (id, tier)
        SELECT DISTINCT uid, 'self_hosted'
        FROM (
            SELECT user_id AS uid FROM user_books
            UNION
            SELECT created_by_user_id AS uid
            FROM books_catalog
            WHERE created_by_user_id IS NOT NULL
        ) AS existing_users
        WHERE LENGTH(BTRIM(uid)) > 0
        ON CONFLICT(id) DO NOTHING;

        SELECT EXISTS (
            SELECT 1
            FROM pg_constraint
            WHERE conrelid = 'user_books'::regclass
              AND contype = 'f'
              AND confrelid = 'users'::regclass
              AND confdeltype = 'c'
        )
        INTO has_user_fk;

        IF NOT has_user_fk THEN
            FOR legacy_constraint IN
                SELECT conname
                FROM pg_constraint
                WHERE conrelid = 'user_books'::regclass
                  AND contype = 'f'
                  AND confrelid = 'users'::regclass
            LOOP
                EXECUTE format('ALTER TABLE user_books DROP CONSTRAINT %I', legacy_constraint);
            END LOOP;

            ALTER TABLE user_books
            ADD CONSTRAINT user_books_user_id_fkey
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE;
        END IF;

        SELECT EXISTS (
            SELECT 1
            FROM pg_constraint
            WHERE conrelid = 'user_books'::regclass
              AND contype = 'f'
              AND confrelid = 'books_catalog'::regclass
              AND confdeltype = 'r'
        )
        INTO has_book_restrict_fk;

        IF NOT has_book_restrict_fk THEN
            FOR legacy_constraint IN
                SELECT conname
                FROM pg_constraint
                WHERE conrelid = 'user_books'::regclass
                  AND contype = 'f'
                  AND confrelid = 'books_catalog'::regclass
            LOOP
                EXECUTE format('ALTER TABLE user_books DROP CONSTRAINT %I', legacy_constraint);
            END LOOP;

            ALTER TABLE user_books
            ADD CONSTRAINT user_books_book_id_fkey
            FOREIGN KEY (book_id) REFERENCES books_catalog(id) ON DELETE RESTRICT;
        END IF;

        SELECT conname
        INTO legacy_constraint
        FROM pg_constraint
        WHERE conrelid = 'user_books'::regclass
          AND contype = 'c'
          AND pg_get_constraintdef(oid) ILIKE '%rating%'
          AND (
              pg_get_constraintdef(oid) ~* 'between\\s+1\\s+and\\s+5'
              OR pg_get_constraintdef(oid) ~* 'rating\\s*>=\\s*1.*rating\\s*<=\\s*5'
          )
          AND pg_get_constraintdef(oid) NOT ILIKE '%10%'
        LIMIT 1;

        IF legacy_constraint IS NOT NULL THEN
            EXECUTE format('ALTER TABLE user_books DROP CONSTRAINT %I', legacy_constraint);
            UPDATE user_books SET rating = rating * 2 WHERE rating IS NOT NULL;
        END IF;

        SELECT EXISTS (
            SELECT 1
            FROM pg_constraint
            WHERE conrelid = 'user_books'::regclass
              AND contype = 'c'
              AND pg_get_constraintdef(oid) ILIKE '%rating%'
              AND pg_get_constraintdef(oid) ILIKE '%10%'
        )
        INTO has_ten_point_check;

        IF NOT has_ten_point_check THEN
            ALTER TABLE user_books
            ADD CONSTRAINT user_books_rating_check
            CHECK (rating IS NULL OR (rating BETWEEN 0 AND 10));
        END IF;
    END $$;
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_user_books_user_book ON user_books(user_id, book_id)",
    "CREATE INDEX IF NOT EXISTS idx_user_books_user_id ON user_books(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_user_books_book_id ON user_books(book_id)",
    "CREATE INDEX IF NOT EXISTS idx_user_books_rating ON user_books(rating)",
    """
    CREATE TABLE IF NOT EXISTS reading_sessions (
        id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
        user_book_id INTEGER NOT NULL REFERENCES user_books(id) ON DELETE CASCADE,
        session_date TEXT NOT NULL CHECK (LENGTH(BTRIM(session_date)) = 10),
        pages_read INTEGER CHECK (pages_read IS NULL OR pages_read > 0),
        current_page INTEGER CHECK (current_page IS NULL OR current_page >= 0),
        duration_minutes INTEGER CHECK (duration_minutes IS NULL OR duration_minutes > 0),
        current_chapter TEXT,
        notes TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    (
        "CREATE INDEX IF NOT EXISTS idx_reading_sessions_user_book_date "
        "ON reading_sessions(user_book_id, session_date DESC, id DESC)"
    ),
    "CREATE INDEX IF NOT EXISTS idx_reading_sessions_date ON reading_sessions(session_date)",
    f"""
    CREATE TABLE IF NOT EXISTS user_book_overrides (
        id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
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
        genres JSONB,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(user_id, book_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_user_book_overrides_book_id ON user_book_overrides(book_id)",
    "CREATE INDEX IF NOT EXISTS idx_user_book_overrides_user_id ON user_book_overrides(user_id)",
    """
    CREATE TABLE IF NOT EXISTS reading_goals (
        user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        year INTEGER NOT NULL CHECK (year BETWEEN 1900 AND 2999),
        target_books INTEGER CHECK (target_books IS NULL OR (target_books BETWEEN 1 AND 10000)),
        target_pages INTEGER CHECK (target_pages IS NULL OR (target_pages BETWEEN 1 AND 10000000)),
        target_listening_minutes INTEGER CHECK (
            target_listening_minutes IS NULL OR (target_listening_minutes BETWEEN 1 AND 525600)
        ),
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (user_id, year),
        CHECK (
            target_books IS NOT NULL
            OR target_pages IS NOT NULL
            OR target_listening_minutes IS NOT NULL
        )
    )
    """,
    ("CREATE INDEX IF NOT EXISTS idx_reading_goals_user_year ON reading_goals(user_id, year DESC)"),
    f"""
    CREATE TABLE IF NOT EXISTS user_shelves (
        id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
        user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        name TEXT NOT NULL CHECK (LENGTH(BTRIM(name)) > 0),
        slug TEXT NOT NULL CHECK (LENGTH(BTRIM(slug)) > 0),
        color TEXT CHECK (color IS NULL OR color IN ({_SHELF_COLOR_SQL_VALUES})),
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE(user_id, slug)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_user_shelves_user_id ON user_shelves(user_id)",
    """
    CREATE TABLE IF NOT EXISTS user_book_shelves (
        user_book_id INTEGER NOT NULL REFERENCES user_books(id) ON DELETE CASCADE,
        shelf_id INTEGER NOT NULL REFERENCES user_shelves(id) ON DELETE CASCADE,
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (user_book_id, shelf_id)
    )
    """,
    ("CREATE INDEX IF NOT EXISTS idx_user_book_shelves_shelf_id ON user_book_shelves(shelf_id)"),
    """
    CREATE TABLE IF NOT EXISTS book_quotes (
        id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
        user_book_id INTEGER NOT NULL REFERENCES user_books(id) ON DELETE CASCADE,
        quote_text TEXT NOT NULL CHECK (LENGTH(BTRIM(quote_text)) > 0),
        page_number INTEGER CHECK (page_number IS NULL OR page_number > 0),
        chapter TEXT,
        note TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    (
        "CREATE INDEX IF NOT EXISTS idx_book_quotes_user_book_id "
        "ON book_quotes(user_book_id, id DESC)"
    ),
)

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
           SELECT COALESCE(
               jsonb_agg(
                   jsonb_build_object(
                       'id', us.id,
                       'user_id', us.user_id,
                       'name', us.name,
                       'slug', us.slug,
                       'color', us.color,
                       'created_at', us.created_at
                   )
                   ORDER BY LOWER(us.name) ASC, us.id ASC
               ),
               '[]'::jsonb
           )
           FROM user_book_shelves ubs
           JOIN user_shelves us ON us.id = ubs.shelf_id
           WHERE ubs.user_book_id = user_books.id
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

_POSTGRES_USER_BOOK_ORDER_BY: dict[tuple[str, str], str] = {
    ("title", "asc"): "LOWER(books_catalog.title) ASC, user_books.id ASC",
    ("title", "desc"): "LOWER(books_catalog.title) DESC, user_books.id ASC",
    ("author", "asc"): (
        "LOWER(books_catalog.authors->>0) ASC NULLS LAST, "
        "LOWER(books_catalog.title) ASC, user_books.id ASC"
    ),
    ("author", "desc"): (
        "LOWER(books_catalog.authors->>0) DESC NULLS LAST, "
        "LOWER(books_catalog.title) ASC, user_books.id ASC"
    ),
    ("rating", "asc"): (
        "user_books.rating ASC NULLS LAST, LOWER(books_catalog.title) ASC, user_books.id ASC"
    ),
    ("rating", "desc"): (
        "user_books.rating DESC NULLS LAST, LOWER(books_catalog.title) ASC, user_books.id ASC"
    ),
    ("status", "asc"): ("user_books.status ASC, LOWER(books_catalog.title) ASC, user_books.id ASC"),
    ("status", "desc"): (
        "user_books.status DESC, LOWER(books_catalog.title) ASC, user_books.id ASC"
    ),
    ("read_date", "asc"): (
        "user_books.read_date ASC NULLS LAST, LOWER(books_catalog.title) ASC, user_books.id ASC"
    ),
    ("read_date", "desc"): (
        "user_books.read_date DESC NULLS LAST, LOWER(books_catalog.title) ASC, user_books.id ASC"
    ),
    ("publish_date", "asc"): (
        "COALESCE(ubo.publish_date, books_catalog.publish_date) ASC NULLS LAST, "
        "LOWER(books_catalog.title) ASC, user_books.id ASC"
    ),
    ("publish_date", "desc"): (
        "COALESCE(ubo.publish_date, books_catalog.publish_date) DESC NULLS LAST, "
        "LOWER(books_catalog.title) ASC, user_books.id ASC"
    ),
    ("rereads", "asc"): (
        "user_books.rereads ASC, LOWER(books_catalog.title) ASC, user_books.id ASC"
    ),
    ("rereads", "desc"): (
        "user_books.rereads DESC, LOWER(books_catalog.title) ASC, user_books.id ASC"
    ),
    ("created_at", "asc"): "books_catalog.created_at ASC, user_books.id ASC",
    ("created_at", "desc"): "books_catalog.created_at DESC, user_books.id DESC",
}

_POSTGRES_WORK_RANKINGS_SELECT = """
SELECT works.id AS work_id,
       works.external_key,
       works.match_key,
       works.canonical_title,
       works.authors,
       COALESCE(
           (
               ARRAY_AGG(ubo.genres ORDER BY user_books.id ASC)
               FILTER (WHERE ubo.genres IS NOT NULL)
           )[1],
           works.genres
       ) AS genres,
       works.first_publish_date,
       COALESCE(
           (
               ARRAY_AGG(ubo.literary_form ORDER BY user_books.id ASC)
               FILTER (WHERE ubo.literary_form IS NOT NULL)
           )[1],
           works.literary_form
       ) AS literary_form,
       (
           SELECT COUNT(*)
           FROM books_catalog AS bc_all
           WHERE bc_all.work_id = works.id
             AND (bc_all.created_by_user_id IS NULL OR bc_all.created_by_user_id = %s)
       ) AS edition_count,
       COUNT(user_books.id) AS tracked_editions,
       MAX(user_books.rating) AS best_rating,
       AVG(user_books.rating) AS average_rating,
       COALESCE(SUM(user_books.rereads), 0) AS total_rereads,
       STRING_AGG(books_catalog.isbn, ',' ORDER BY books_catalog.isbn)
           FILTER (WHERE books_catalog.isbn IS NOT NULL) AS tracked_isbns
FROM user_books
JOIN books_catalog ON books_catalog.id = user_books.book_id
JOIN works ON works.id = books_catalog.work_id
LEFT JOIN user_book_overrides ubo
       ON ubo.user_id = user_books.user_id AND ubo.book_id = books_catalog.id
WHERE user_books.user_id = %s
GROUP BY works.id
ORDER BY MAX(user_books.rating) DESC NULLS LAST,
         AVG(user_books.rating) DESC NULLS LAST,
         LOWER(works.canonical_title) ASC,
         works.id ASC
"""


class PostgresBookRepository:
    def __init__(
        self,
        dsn: str | None = None,
        *,
        connection: Any | None = None,
        initialize_schema: bool = True,
    ) -> None:
        clean_dsn: str | None = None
        owns_connection = False
        if connection is not None:
            self._connection = connection
        elif dsn is not None and dsn.strip():
            clean_dsn = dsn.strip()
            self._connection = _connect_postgres(clean_dsn)
            owns_connection = True
        else:
            raise ValueError("PostgresBookRepository requires either a DSN or a connection.")

        try:
            if initialize_schema:
                if clean_dsn is None:
                    self._initialize_schema()
                else:
                    with _INITIALIZED_POSTGRES_DSNS_LOCK:
                        if clean_dsn not in _INITIALIZED_POSTGRES_DSNS:
                            self._initialize_schema()
                            _INITIALIZED_POSTGRES_DSNS.add(clean_dsn)
        except Exception:
            if owns_connection:
                self._connection.close()
            raise

    def _initialize_schema(self) -> None:
        with self._connection.transaction():
            for statement in _POSTGRES_SCHEMA_STATEMENTS:
                self._connection.execute(statement)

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

    def _ensure_user(self, user_id: str) -> None:
        self._connection.execute(
            """
            INSERT INTO users (id, tier)
            VALUES (%s, 'self_hosted')
            ON CONFLICT(id) DO NOTHING
            """,
            (user_id,),
        )

    def _enrich_work_row(
        self,
        row: Mapping[str, Any],
        *,
        authors: list[str] | None = None,
        genres: list[str] | None = None,
        publish_date: str | None = None,
        external_key: str | None = None,
        match_key: str | None = None,
        literary_form: LiteraryForm | None = None,
        preserve_explicit_broad: bool = False,
    ) -> None:
        existing_authors = normalize_authors(_decode_authors(row["authors"]))
        merged_authors = normalize_authors(existing_authors + (authors or []))
        updated_authors = merged_authors if merged_authors else existing_authors

        existing_genres = _decode_genres(row["genres"])
        updated_genres = _merge_genres(
            existing_genres,
            genres,
            preserve_explicit_broad=preserve_explicit_broad,
        )

        clean_existing_date = normalize_publish_date(row["first_publish_date"])
        clean_incoming_date = normalize_publish_date(publish_date)
        updated_date = _earliest_publish_date(clean_existing_date, clean_incoming_date)

        updated_external_key = row["external_key"] or normalize_work_key(external_key)
        updated_match_key = row["match_key"] or (match_key or "")
        updated_literary_form = _row_get(row, "literary_form") or literary_form

        self._connection.execute(
            """
            UPDATE works
            SET external_key = %s,
                match_key = %s,
                authors = %s::jsonb,
                genres = %s::jsonb,
                first_publish_date = %s,
                literary_form = %s
            WHERE id = %s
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
                    "WHERE match_key = %s "
                    "AND ("
                    "NOT EXISTS ("
                    "SELECT 1 FROM books_catalog AS bc_any WHERE bc_any.work_id = works.id"
                    ") "
                    "OR EXISTS ("
                    "SELECT 1 FROM books_catalog AS bc_vis "
                    "WHERE bc_vis.work_id = works.id "
                    "AND (bc_vis.created_by_user_id IS NULL OR bc_vis.created_by_user_id = %s)"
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
                            WHERE work_id = %s
                              AND (
                                  isbn IS NOT NULL
                                  OR created_by_user_id IS NULL
                                  OR created_by_user_id != %s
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
                    f"{_WORK_SELECT} WHERE external_key = %s",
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
                    f"WHERE match_key = %s {external_key_guard}"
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

        inserted = self._connection.execute(
            """
            INSERT INTO works (
                external_key, match_key, canonical_title, authors, genres,
                first_publish_date, literary_form
            )
            VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s, %s)
            ON CONFLICT(external_key) DO NOTHING
            RETURNING id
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
        ).fetchone()
        if inserted is None and clean_external_key is not None:
            existing = self._connection.execute(
                f"{_WORK_SELECT} WHERE external_key = %s",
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
        if inserted is None:
            raise RuntimeError("Work insert did not return a row ID.")
        return int(inserted["id"])

    def get_book_by_id(self, book_id: int) -> Book | None:
        if not _is_positive_id(book_id):
            return None
        row = self._connection.execute(
            f"{_BOOK_SELECT} WHERE books_catalog.id = %s",
            (book_id,),
        ).fetchone()
        return _book_from_row(row) if row is not None else None

    def get_book_by_isbn(self, isbn: str) -> Book | None:
        if not validate_isbn(isbn):
            return None

        canonical_isbn = to_isbn13(isbn)
        row = self._connection.execute(
            f"{_BOOK_SELECT} WHERE books_catalog.isbn = %s",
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
        authors_json = json.dumps(book.authors, ensure_ascii=False)
        genres_json = (
            json.dumps(book.genres, ensure_ascii=False) if book.genres is not None else None
        )

        with self._connection.transaction():
            if created_by_user_id is not None:
                self._ensure_user(created_by_user_id)

            if canonical_isbn is not None:
                existing_row = self._connection.execute(
                    "SELECT id FROM books_catalog WHERE isbn = %s",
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
                authors_json,
                genres_json,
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
                    VALUES (
                        %s, %s, %s, %s::jsonb, %s::jsonb, %s,
                        %s, %s, %s, %s, %s, %s, %s, %s
                    )
                    ON CONFLICT(isbn) DO NOTHING
                    """,
                    params,
                )
                row = self._connection.execute(
                    "SELECT id FROM books_catalog WHERE isbn = %s",
                    (canonical_isbn,),
                ).fetchone()
                if row is None:
                    raise RuntimeError("Book insert completed without a catalog row.")
                return int(row["id"])

            inserted = self._connection.execute(
                """
                INSERT INTO books_catalog (
                    isbn, work_id, title, authors, genres, publish_date,
                    format, page_count, duration_minutes, language, publisher,
                    cover_url, source, created_by_user_id
                )
                VALUES (
                    %s, %s, %s, %s::jsonb, %s::jsonb, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s
                )
                RETURNING id
                """,
                params,
            ).fetchone()

        if inserted is None:
            raise RuntimeError("Book insert did not return a row ID.")
        return int(inserted["id"])

    def search_by_title(self, query: str) -> list[Book]:
        cleaned = query.strip()
        if not cleaned:
            return []

        pattern = _escape_like_pattern(cleaned)
        rows = self._connection.execute(
            f"{_BOOK_SELECT} "
            "WHERE books_catalog.title ILIKE %s ESCAPE '\\' "
            "ORDER BY LOWER(books_catalog.title) ASC, books_catalog.id ASC",
            (pattern,),
        ).fetchall()
        return [_book_from_row(row) for row in rows]

    def get_work_by_id(self, work_id: int) -> Work | None:
        if not _is_positive_id(work_id):
            return None
        row = self._connection.execute(
            f"{_WORK_SELECT} WHERE id = %s",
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
            WHERE books_catalog.isbn = %s
            """,
            (canonical_isbn,),
        ).fetchone()
        return _work_from_row(row) if row is not None else None

    def list_works(self) -> list[Work]:
        rows = self._connection.execute(
            f"{_WORK_SELECT} ORDER BY LOWER(canonical_title) ASC, id ASC"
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
                "AND (bc_vis.created_by_user_id IS NULL OR bc_vis.created_by_user_id = %s)"
                "))"
            )
            params.append(clean_user_id)

        if q is not None and q.strip():
            pattern = _escape_like_pattern(q.strip())
            conditions.append(
                "(works.canonical_title ILIKE %s ESCAPE '\\' "
                "OR EXISTS ("
                "SELECT 1 FROM jsonb_array_elements_text(works.authors) AS author_elem "
                "WHERE author_elem ILIKE %s ESCAPE '\\'"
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
            "ORDER BY LOWER(canonical_title) ASC, id ASC "
            "LIMIT %s OFFSET %s",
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
            scoped_select = _USER_BOOK_EDITION_SELECT.format(user_param="%s")
            if tracked_only:
                rows = self._connection.execute(
                    f"{scoped_select} "
                    "WHERE books_catalog.work_id = %s "
                    "AND (books_catalog.created_by_user_id IS NULL "
                    "OR books_catalog.created_by_user_id = %s) "
                    "AND EXISTS ("
                    "SELECT 1 FROM user_books "
                    "WHERE user_books.book_id = books_catalog.id "
                    "AND user_books.user_id = %s"
                    ") "
                    "ORDER BY COALESCE(ubo.language, books_catalog.language) ASC NULLS LAST, "
                    "books_catalog.isbn ASC NULLS LAST, books_catalog.id ASC",
                    (clean_user_id, work_id, clean_user_id, clean_user_id),
                ).fetchall()
            else:
                rows = self._connection.execute(
                    f"{scoped_select} "
                    "WHERE books_catalog.work_id = %s "
                    "AND (books_catalog.created_by_user_id IS NULL "
                    "OR books_catalog.created_by_user_id = %s) "
                    "ORDER BY COALESCE(ubo.language, books_catalog.language) ASC NULLS LAST, "
                    "books_catalog.isbn ASC NULLS LAST, books_catalog.id ASC",
                    (clean_user_id, work_id, clean_user_id),
                ).fetchall()
        else:
            rows = self._connection.execute(
                f"{_BOOK_SELECT} "
                "WHERE books_catalog.work_id = %s "
                "ORDER BY books_catalog.language ASC NULLS LAST, "
                "books_catalog.isbn ASC NULLS LAST, books_catalog.id ASC",
                (work_id,),
            ).fetchall()
        return [_book_from_row(row) for row in rows]

    def link_edition_to_work(self, isbn: str, target_work_id: int) -> None:
        if not validate_isbn(isbn):
            raise ValueError("Cannot link an invalid ISBN.")
        if not _is_positive_id(target_work_id):
            raise ValueError(f"Work {target_work_id} not found.")

        canonical_isbn = to_isbn13(isbn)
        with self._connection.transaction():
            edition = self._connection.execute(
                "SELECT id, work_id, authors, genres, publish_date "
                "FROM books_catalog WHERE isbn = %s",
                (canonical_isbn,),
            ).fetchone()
            if edition is None:
                raise ValueError(f"Book with ISBN {canonical_isbn} not found.")

            target_work = self._connection.execute(
                f"{_WORK_SELECT} WHERE id = %s",
                (target_work_id,),
            ).fetchone()
            if target_work is None:
                raise ValueError(f"Work {target_work_id} not found.")

            old_work_id = edition["work_id"]
            if old_work_id == target_work_id:
                return

            self._connection.execute(
                "UPDATE books_catalog SET work_id = %s WHERE id = %s",
                (target_work_id, int(edition["id"])),
            )
            inherited_external_key: str | None = None
            inherited_literary_form: LiteraryForm | None = None
            if old_work_id is not None:
                remaining = self._connection.execute(
                    "SELECT COUNT(*) AS cnt FROM books_catalog WHERE work_id = %s",
                    (int(old_work_id),),
                ).fetchone()
                if remaining is not None and int(remaining["cnt"]) == 0:
                    old_work = self._connection.execute(
                        f"{_WORK_SELECT} WHERE id = %s",
                        (int(old_work_id),),
                    ).fetchone()
                    if old_work is not None:
                        inherited_external_key = old_work["external_key"]
                        inherited_literary_form = _row_get(old_work, "literary_form")
                    self._connection.execute(
                        "DELETE FROM works WHERE id = %s",
                        (int(old_work_id),),
                    )

            self._enrich_work_row(
                target_work,
                authors=normalize_authors(_decode_authors(edition["authors"])),
                genres=_decode_genres(edition["genres"]),
                publish_date=edition["publish_date"],
                external_key=(
                    inherited_external_key if target_work["external_key"] is None else None
                ),
                literary_form=inherited_literary_form,
            )

    def merge_works(self, source_work_id: int, target_work_id: int) -> Work:
        if not _is_positive_id(source_work_id):
            raise ValueError(f"Work {source_work_id} not found.")
        if not _is_positive_id(target_work_id):
            raise ValueError(f"Work {target_work_id} not found.")
        with self._connection.transaction():
            source = self._connection.execute(
                f"{_WORK_SELECT} WHERE id = %s",
                (source_work_id,),
            ).fetchone()
            if source is None:
                raise ValueError(f"Work {source_work_id} not found.")

            target = self._connection.execute(
                f"{_WORK_SELECT} WHERE id = %s",
                (target_work_id,),
            ).fetchone()
            if target is None:
                raise ValueError(f"Work {target_work_id} not found.")

            if source_work_id == target_work_id:
                return _work_from_row(target)

            self._connection.execute(
                "UPDATE books_catalog SET work_id = %s WHERE work_id = %s",
                (target_work_id, source_work_id),
            )
            self._connection.execute(
                "DELETE FROM works WHERE id = %s",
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
                f"{_WORK_SELECT} WHERE id = %s",
                (target_work_id,),
            ).fetchone()

        if merged is None:
            raise RuntimeError("Merged work could not be reloaded.")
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

        with self._connection.transaction():
            self._ensure_user(clean_user_id)
            row = self._connection.execute(
                """
                INSERT INTO user_books (
                    user_id, book_id, status, rating, rereads, notes, read_date,
                    lent_to, lent_date
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING id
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
            ).fetchone()

        if row is None:
            raise RuntimeError("User book insert did not return a row ID.")
        return int(row["id"])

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

        with self._connection.transaction():
            self._ensure_user(clean_user_id)
            row = self._connection.execute(
                """
                INSERT INTO user_books (
                    user_id, book_id, status, rating, rereads, notes, read_date,
                    lent_to, lent_date
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT(user_id, book_id) DO UPDATE SET
                    status = EXCLUDED.status,
                    rating = EXCLUDED.rating,
                    rereads = EXCLUDED.rereads,
                    notes = EXCLUDED.notes,
                    read_date = EXCLUDED.read_date,
                    lent_to = EXCLUDED.lent_to,
                    lent_date = EXCLUDED.lent_date
                RETURNING id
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
            ).fetchone()

        if row is None:
            raise RuntimeError("User book save completed without a record row.")
        return int(row["id"])

    def get_user_book_by_id(self, user_id: str, record_id: int) -> UserBook | None:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(record_id):
            return None

        row = self._connection.execute(
            f"{_USER_BOOK_SELECT} WHERE user_books.user_id = %s AND user_books.id = %s",
            (clean_user_id, record_id),
        ).fetchone()
        return _user_book_from_row(row) if row is not None else None

    def get_user_book_by_isbn(self, user_id: str, isbn: str) -> UserBook | None:
        clean_user_id = _validate_user_id(user_id)
        if not validate_isbn(isbn):
            return None

        canonical_isbn = to_isbn13(isbn)
        row = self._connection.execute(
            f"{_USER_BOOK_SELECT} WHERE user_books.user_id = %s AND books_catalog.isbn = %s",
            (clean_user_id, canonical_isbn),
        ).fetchone()
        return _user_book_from_row(row) if row is not None else None

    def list_user_books(self, user_id: str) -> list[UserBook]:
        clean_user_id = _validate_user_id(user_id)
        rows = self._connection.execute(
            f"{_USER_BOOK_SELECT} "
            "WHERE user_books.user_id = %s "
            "ORDER BY LOWER(books_catalog.title) ASC, user_books.id ASC",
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
        with self._connection.transaction():
            cursor = self._connection.execute(
                """
                UPDATE user_books
                SET status = %s,
                    rating = %s,
                    rereads = %s,
                    notes = %s,
                    read_date = %s,
                    lent_to = %s,
                    lent_date = %s
                WHERE user_id = %s
                  AND book_id = (SELECT id FROM books_catalog WHERE isbn = %s)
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

        with self._connection.transaction():
            cursor = self._connection.execute(
                """
                UPDATE user_books
                SET status = %s,
                    rating = %s,
                    rereads = %s,
                    notes = %s,
                    read_date = %s,
                    lent_to = %s,
                    lent_date = %s
                WHERE user_id = %s
                  AND id = %s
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

        assignments = ", ".join(f"{column} = %s" for column in updates)
        params = [*updates.values(), clean_user_id, canonical_isbn]
        with self._connection.transaction():
            cursor = self._connection.execute(
                f"""
                UPDATE user_books
                SET {assignments}
                WHERE user_id = %s
                  AND book_id = (SELECT id FROM books_catalog WHERE isbn = %s)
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

        assignments = ", ".join(f"{column} = %s" for column in updates)
        params = [*updates.values(), clean_user_id, record_id]
        with self._connection.transaction():
            cursor = self._connection.execute(
                f"""
                UPDATE user_books
                SET {assignments}
                WHERE user_id = %s
                  AND id = %s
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
            WHERE user_books.user_id = %s
              AND user_books.id = %s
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
                WHERE work_id = %s
                  AND id != %s
                  AND (
                      isbn IS NOT NULL
                      OR created_by_user_id IS NULL
                      OR created_by_user_id != %s
                  )
                LIMIT 1
                """,
                (work_id, book_id, clean_user_id),
            ).fetchone()
            if shared_work_row is not None:
                is_private_manual = False
        if isolate_user_override and not is_private_manual:
            with self._connection.transaction():
                existing_override = self._connection.execute(
                    f"{_EDITION_OVERRIDE_SELECT} WHERE user_id = %s AND book_id = %s",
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
                        "DELETE FROM user_book_overrides WHERE user_id = %s AND book_id = %s",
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
                        VALUES (
                            %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, CURRENT_TIMESTAMP
                        )
                        ON CONFLICT(user_id, book_id) DO UPDATE SET
                            format = EXCLUDED.format,
                            language = EXCLUDED.language,
                            page_count = EXCLUDED.page_count,
                            duration_minutes = EXCLUDED.duration_minutes,
                            publisher = EXCLUDED.publisher,
                            publish_date = EXCLUDED.publish_date,
                            cover_url = EXCLUDED.cover_url,
                            literary_form = EXCLUDED.literary_form,
                            genres = EXCLUDED.genres,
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

        with self._connection.transaction():
            if catalog_updates:
                assignment_parts: list[str] = []
                params: list[Any] = []
                for column, value in catalog_updates.items():
                    if column == "genres":
                        assignment_parts.append(f"{column} = %s::jsonb")
                        params.append(
                            json.dumps(value, ensure_ascii=False) if value is not None else None
                        )
                    else:
                        assignment_parts.append(f"{column} = %s")
                        params.append(value)
                params.append(book_id)
                self._connection.execute(
                    f"""
                    UPDATE books_catalog
                    SET {", ".join(assignment_parts)}
                    WHERE id = %s
                    """,
                    tuple(params),
                )

            if work_id is not None and not isinstance(work_literary_form, _UnsetType):
                self._connection.execute(
                    """
                    UPDATE works
                    SET literary_form = %s
                    WHERE id = %s
                    """,
                    (work_literary_form, work_id),
                )

            if work_id is not None and genres_changed:
                edition_genre_rows = self._connection.execute(
                    "SELECT genres FROM books_catalog WHERE work_id = %s",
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
                    SET genres = %s::jsonb
                    WHERE id = %s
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
            "SELECT book_id FROM user_books WHERE user_id = %s AND id = %s",
            (clean_user_id, record_id),
        ).fetchone()
        if owner_row is None:
            return None
        book_id = int(owner_row["book_id"])
        with self._connection.transaction():
            self._connection.execute(
                "DELETE FROM user_book_overrides WHERE user_id = %s AND book_id = %s",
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
            WHERE user_books.user_id = %s AND user_books.id = %s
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
            f"{_EDITION_OVERRIDE_SELECT} WHERE book_id = %s ORDER BY id ASC",
            (int(owner_row["book_id"]),),
        ).fetchall()
        return record.book, [_edition_override_from_row(row) for row in override_rows]

    def count_user_books(self, user_id: str) -> int:
        clean_user_id = _validate_user_id(user_id)
        row = self._connection.execute(
            "SELECT COUNT(*) AS total FROM user_books WHERE user_id = %s",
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
            "DELETE FROM user_book_overrides WHERE user_id = %s AND book_id = %s",
            (user_id, book_id),
        )
        if isbn is None and created_by_user_id == user_id:
            self._connection.execute(
                """
                DELETE FROM books_catalog
                WHERE id = %s
                  AND isbn IS NULL
                  AND NOT EXISTS (SELECT 1 FROM user_books WHERE book_id = %s)
                """,
                (book_id, book_id),
            )
            if work_id is not None:
                self._connection.execute(
                    """
                    DELETE FROM works
                    WHERE id = %s
                      AND NOT EXISTS (SELECT 1 FROM books_catalog WHERE work_id = %s)
                    """,
                    (work_id, work_id),
                )

    def delete_user_book(self, user_id: str, isbn: str) -> bool:
        clean_user_id = _validate_user_id(user_id)
        if not validate_isbn(isbn):
            return False

        canonical_isbn = to_isbn13(isbn)
        with self._connection.transaction():
            target = self._connection.execute(
                """
                SELECT user_books.id AS record_id,
                       books_catalog.id AS book_id,
                       books_catalog.isbn AS isbn,
                       books_catalog.work_id AS work_id,
                       books_catalog.created_by_user_id AS created_by_user_id
                FROM user_books
                JOIN books_catalog ON books_catalog.id = user_books.book_id
                WHERE user_books.user_id = %s
                  AND books_catalog.isbn = %s
                """,
                (clean_user_id, canonical_isbn),
            ).fetchone()
            if target is None:
                return False
            cursor = self._connection.execute(
                "DELETE FROM user_books WHERE user_id = %s AND id = %s",
                (clean_user_id, int(target["record_id"])),
            )
            if not cursor.rowcount or cursor.rowcount == 0:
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

        with self._connection.transaction():
            target = self._connection.execute(
                """
                SELECT books_catalog.id AS book_id,
                       books_catalog.isbn AS isbn,
                       books_catalog.work_id AS work_id,
                       books_catalog.created_by_user_id AS created_by_user_id
                FROM user_books
                JOIN books_catalog ON books_catalog.id = user_books.book_id
                WHERE user_books.user_id = %s
                  AND user_books.id = %s
                """,
                (clean_user_id, record_id),
            ).fetchone()
            if target is None:
                return False
            cursor = self._connection.execute(
                """
                DELETE FROM user_books
                WHERE user_id = %s
                  AND id = %s
                """,
                (clean_user_id, record_id),
            )
            if not cursor.rowcount or cursor.rowcount == 0:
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
        if order_key not in _POSTGRES_USER_BOOK_ORDER_BY:
            raise ValueError(f"Invalid sort options ({sort_by!r}, {sort_dir!r}).")
        order_by_sql = _POSTGRES_USER_BOOK_ORDER_BY[order_key]

        conditions: list[str] = ["user_books.user_id = %s"]
        params: list[object] = [clean_user_id]
        impossible_match = False

        if q is not None and q.strip():
            q_clean = q.strip()
            q_pattern = _escape_like_pattern(q_clean)
            q_clauses = [
                "books_catalog.title ILIKE %s ESCAPE '\\'",
                (
                    "EXISTS ("
                    "SELECT 1 FROM jsonb_array_elements_text(books_catalog.authors) "
                    "AS author_elem "
                    "WHERE author_elem ILIKE %s ESCAPE '\\'"
                    ")"
                ),
            ]
            params.extend([q_pattern, q_pattern])
            exact_isbn13, isbn_fragment = _extract_isbn_search_terms(q_clean)
            if exact_isbn13 is not None:
                q_clauses.append("books_catalog.isbn = %s")
                params.append(exact_isbn13)
            elif isbn_fragment is not None:
                q_clauses.append("books_catalog.isbn LIKE %s ESCAPE '\\'")
                params.append(_escape_like_pattern(isbn_fragment))
            conditions.append(f"({' OR '.join(q_clauses)})")

        if title is not None and title.strip():
            conditions.append("books_catalog.title ILIKE %s ESCAPE '\\'")
            params.append(_escape_like_pattern(title.strip()))

        if author is not None and author.strip():
            conditions.append(
                "EXISTS ("
                "SELECT 1 FROM jsonb_array_elements_text(books_catalog.authors) AS author_elem "
                "WHERE author_elem ILIKE %s ESCAPE '\\'"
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
                    "SELECT 1 FROM jsonb_array_elements_text("
                    "COALESCE(ubo.genres, books_catalog.genres)) AS genre_elem "
                    "WHERE LOWER(genre_elem) = LOWER(%s)"
                    ")"
                )
                params.append(target_genre)

        if status is not None and status.strip():
            conditions.append("user_books.status = %s")
            params.append(validate_reading_status(status))

        if min_rating is not None:
            validated_min_rating = validate_rating(min_rating)
            conditions.append("user_books.rating >= %s")
            params.append(validated_min_rating)

        if language is not None and language.strip():
            target_language = normalize_language(language) or language.strip().lower()
            conditions.append("LOWER(COALESCE(ubo.language, books_catalog.language)) = LOWER(%s)")
            params.append(target_language)

        if literary_form is not None and literary_form.strip():
            validated_literary_form = validate_literary_form(literary_form)
            conditions.append("COALESCE(ubo.literary_form, works.literary_form) = %s")
            params.append(validated_literary_form)

        if book_format is not None and book_format.strip():
            validated_format = validate_book_format(book_format)
            conditions.append("COALESCE(ubo.format, books_catalog.format) = %s")
            params.append(validated_format)

        if shelf is not None and shelf.strip():
            shelf_slug = shelf.strip().lower()
            conditions.append(
                "EXISTS ("
                "SELECT 1 FROM user_book_shelves ubs "
                "JOIN user_shelves us ON us.id = ubs.shelf_id "
                "WHERE ubs.user_book_id = user_books.id "
                "AND us.user_id = %s AND LOWER(us.slug) = %s"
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
            f"{_USER_BOOK_SELECT} WHERE {where_sql} ORDER BY {order_by_sql} LIMIT %s OFFSET %s",
            tuple([*params, valid_limit, valid_offset]),
        ).fetchall()
        return [_user_book_from_row(row) for row in rows], total

    @staticmethod
    def _work_ranking_from_row(row: Mapping[str, Any]) -> WorkRanking:
        raw_isbns = row["tracked_isbns"]
        isbns = sorted(raw_isbns.split(",")) if raw_isbns else []
        return WorkRanking(
            work=_work_from_row(row, id_column="work_id"),
            edition_count=int(row["edition_count"]),
            tracked_editions=int(row["tracked_editions"]),
            best_rating=int(row["best_rating"]) if row["best_rating"] is not None else None,
            average_rating=(
                float(row["average_rating"]) if row["average_rating"] is not None else None
            ),
            total_rereads=int(row["total_rereads"]),
            isbns=isbns,
        )

    def list_user_work_rankings(self, user_id: str) -> list[WorkRanking]:
        clean_user_id = _validate_user_id(user_id)
        rows = self._connection.execute(
            _POSTGRES_WORK_RANKINGS_SELECT,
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
            WHERE user_books.user_id = %s
            """,
            (clean_user_id,),
        ).fetchone()
        total = int(total_row["total"]) if total_row is not None else 0

        rows = self._connection.execute(
            f"{_POSTGRES_WORK_RANKINGS_SELECT} LIMIT %s OFFSET %s",
            (clean_user_id, clean_user_id, valid_limit, valid_offset),
        ).fetchall()
        return [self._work_ranking_from_row(row) for row in rows], total

    def list_user_analytics_entries(self, user_id: str) -> list[AnalyticsEntry]:
        clean_user_id = _validate_user_id(user_id)
        rows = self._connection.execute(
            f"{_ANALYTICS_ENTRY_SELECT} WHERE user_books.user_id = %s ORDER BY user_books.id ASC",
            (clean_user_id,),
        ).fetchall()
        return [_analytics_entry_from_row(row) for row in rows]

    def list_user_analytics_sessions(self, user_id: str) -> list[AnalyticsSession]:
        clean_user_id = _validate_user_id(user_id)
        rows = self._connection.execute(
            f"{_ANALYTICS_SESSION_SELECT} "
            "WHERE user_books.user_id = %s "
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

        with self._connection.transaction():
            existing = self._connection.execute(
                "SELECT id, status FROM user_books WHERE id = %s AND user_id = %s",
                (record_id, clean_user_id),
            ).fetchone()
            if existing is None:
                return None

            session_row = self._connection.execute(
                """
                INSERT INTO reading_sessions (
                    user_book_id, session_date, pages_read, current_page,
                    duration_minutes, current_chapter, notes
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id, user_book_id, session_date, pages_read, current_page,
                          duration_minutes, current_chapter, notes, created_at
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
            ).fetchone()
            if session_row is None:
                raise RuntimeError("Failed to persist reading session.")

            if str(existing["status"]) == "to_read":
                self._connection.execute(
                    "UPDATE user_books SET status = 'reading' WHERE id = %s AND user_id = %s",
                    (record_id, clean_user_id),
                )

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

        with self._connection.transaction():
            existing = self._connection.execute(
                "SELECT id, status FROM user_books WHERE id = %s AND user_id = %s",
                (record_id, clean_user_id),
            ).fetchone()
            if existing is None:
                return 0

            with self._connection.cursor() as cursor:
                cursor.executemany(
                    """
                    INSERT INTO reading_sessions (
                        user_book_id, session_date, pages_read, current_page,
                        duration_minutes, current_chapter, notes
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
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
                    "UPDATE user_books SET status = 'reading' WHERE id = %s AND user_id = %s",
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
            f"{_READING_SESSION_SELECT} "
            "WHERE user_book_id = %s "
            "ORDER BY session_date DESC, id DESC",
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
        with self._connection.transaction():
            cursor = self._connection.execute(
                """
                DELETE FROM reading_sessions
                WHERE id = %s
                  AND user_book_id = %s
                  AND EXISTS (
                      SELECT 1
                      FROM user_books
                      WHERE user_books.id = reading_sessions.user_book_id
                        AND user_books.user_id = %s
                  )
                """,
                (session_id, record_id, clean_user_id),
            )
            return bool(cursor.rowcount and cursor.rowcount > 0)

    def _load_user_row(self, user_row: Mapping[str, Any] | None) -> User | None:
        if user_row is None:
            return None
        oauth_rows = self._connection.execute(
            f"{_OAUTH_ACCOUNT_SELECT} WHERE user_id = %s ORDER BY provider ASC, id ASC",
            (str(user_row["id"]),),
        ).fetchall()
        return _user_from_row(user_row, oauth_rows)

    def get_user_by_id(self, user_id: str) -> User | None:
        try:
            clean_user_id = _validate_user_id(user_id)
        except ValueError:
            return None
        row = self._connection.execute(
            f"{_USER_SELECT} WHERE id = %s",
            (clean_user_id,),
        ).fetchone()
        return self._load_user_row(row)

    def get_user_by_email(self, email: str) -> User | None:
        clean_email = normalize_email(email)
        if clean_email is None:
            return None
        row = self._connection.execute(
            f"{_USER_SELECT} WHERE LOWER(email) = %s",
            (clean_email,),
        ).fetchone()
        return self._load_user_row(row)

    def get_user_by_username(self, username: str) -> User | None:
        try:
            clean_username = normalize_username(username)
        except ValueError:
            return None
        row = self._connection.execute(
            f"{_USER_SELECT} WHERE LOWER(username) = %s",
            (clean_username,),
        ).fetchone()
        return self._load_user_row(row)

    def get_user_auth_record_by_identifier(self, identifier: str) -> tuple[User, str | None] | None:
        if not isinstance(identifier, str) or not identifier.strip():
            return None
        cleaned = identifier.strip().lower()
        row = self._connection.execute(
            f"{_USER_SELECT} WHERE LOWER(username) = %s OR LOWER(email) = %s LIMIT 1",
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
            "SELECT password_hash FROM users WHERE id = %s",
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

        with self._connection.transaction():
            self._connection.execute("SELECT pg_advisory_xact_lock(714829302)")
            existing_username = self._connection.execute(
                "SELECT id FROM users WHERE LOWER(username) = %s",
                (clean_username,),
            ).fetchone()
            if existing_username is not None:
                raise UsernameAlreadyExistsError(f"Username {clean_username!r} is already taken.")

            if clean_email is not None:
                existing_email = self._connection.execute(
                    "SELECT id FROM users WHERE LOWER(email) = %s",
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
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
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
            except _unique_violation_exceptions() as exc:
                diag = getattr(exc, "diag", None)
                constraint = (getattr(diag, "constraint_name", None) or "").lower()
                if "username" in constraint:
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
        with self._connection.transaction():
            if bump_token_version:
                cursor = self._connection.execute(
                    "UPDATE users SET password_hash = %s, token_version = token_version + 1 "
                    "WHERE id = %s",
                    (password_hash, clean_user_id),
                )
            else:
                cursor = self._connection.execute(
                    "UPDATE users SET password_hash = %s WHERE id = %s",
                    (password_hash, clean_user_id),
                )
            if not cursor.rowcount or cursor.rowcount == 0:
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
            WHERE provider = %s AND provider_user_id = %s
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

        with self._connection.transaction():
            existing_link = self._connection.execute(
                """
                SELECT user_id
                FROM user_oauth_accounts
                WHERE provider = %s AND provider_user_id = %s
                """,
                (valid_provider, clean_provider_user_id),
            ).fetchone()
            if existing_link is not None:
                raise OAuthAccountConflictError(
                    f"This {valid_provider} account is already linked to an existing user."
                )

            if clean_email is not None:
                existing_email = self._connection.execute(
                    "SELECT id FROM users WHERE LOWER(email) = %s",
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
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (clean_user_id, clean_email, clean_display_name, valid_role, valid_tier),
                )
                self._connection.execute(
                    """
                    INSERT INTO user_oauth_accounts (
                        user_id, provider, provider_user_id, provider_email
                    )
                    VALUES (%s, %s, %s, %s)
                    """,
                    (clean_user_id, valid_provider, clean_provider_user_id, clean_provider_email),
                )
            except _unique_violation_exceptions() as exc:
                diag = getattr(exc, "diag", None)
                constraint = (getattr(diag, "constraint_name", None) or "").lower()
                if "email" in constraint:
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

        with self._connection.transaction():
            row = self._connection.execute(
                f"{_USER_SELECT} WHERE id = %s",
                (clean_user_id,),
            ).fetchone()
            if row is None:
                raise ValueError(f"User {clean_user_id!r} not found.")

            if clean_email is not None:
                self._connection.execute(
                    """
                    UPDATE user_oauth_accounts
                    SET provider_email = %s
                    WHERE user_id = %s AND provider = %s AND provider_user_id = %s
                    """,
                    (clean_email, clean_user_id, valid_provider, clean_provider_user_id),
                )

            next_email = row["email"]
            if next_email is None and clean_email is not None:
                conflict = self._connection.execute(
                    "SELECT id FROM users WHERE LOWER(email) = %s AND id != %s",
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
                with self._connection.transaction():
                    self._connection.execute(
                        """
                        UPDATE users
                        SET email = %s,
                            display_name = %s,
                            role = %s,
                            tier = %s
                        WHERE id = %s
                        """,
                        (next_email, next_display_name, next_role, next_tier, clean_user_id),
                    )
            except _unique_violation_exceptions():
                self._connection.execute(
                    """
                    UPDATE users
                    SET display_name = %s,
                        role = %s,
                        tier = %s
                    WHERE id = %s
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

        with self._connection.transaction():
            user_row = self._connection.execute(
                "SELECT id FROM users WHERE id = %s",
                (clean_user_id,),
            ).fetchone()
            if user_row is None:
                raise ValueError(f"User {clean_user_id!r} not found.")

            existing_identity = self._connection.execute(
                """
                SELECT user_id
                FROM user_oauth_accounts
                WHERE provider = %s AND provider_user_id = %s
                """,
                (valid_provider, clean_provider_user_id),
            ).fetchone()
            if existing_identity is not None:
                if str(existing_identity["user_id"]) == clean_user_id:
                    if clean_provider_email is not None:
                        self._connection.execute(
                            """
                            UPDATE user_oauth_accounts
                            SET provider_email = %s
                            WHERE user_id = %s AND provider = %s AND provider_user_id = %s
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
                    WHERE user_id = %s AND provider = %s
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
                        VALUES (%s, %s, %s, %s)
                        """,
                        (
                            clean_user_id,
                            valid_provider,
                            clean_provider_user_id,
                            clean_provider_email,
                        ),
                    )
                except _unique_violation_exceptions() as exc:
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

        with self._connection.transaction():
            user_row = self._connection.execute(
                "SELECT id, password_hash FROM users WHERE id = %s",
                (clean_user_id,),
            ).fetchone()
            if user_row is None:
                return None

            linked_rows = self._connection.execute(
                "SELECT provider FROM user_oauth_accounts WHERE user_id = %s",
                (clean_user_id,),
            ).fetchall()
            linked_providers = [str(r["provider"]) for r in linked_rows]
            if valid_provider not in linked_providers:
                return None

            if len(linked_providers) <= 1 and not user_row["password_hash"]:
                raise LastAuthMethodError("Cannot unlink your only remaining sign-in method.")

            self._connection.execute(
                "DELETE FROM user_oauth_accounts WHERE user_id = %s AND provider = %s",
                (clean_user_id, valid_provider),
            )

        return self.get_user_by_id(clean_user_id)

    def update_user_role(self, user_id: str, role: str) -> User | None:
        valid_role = validate_user_role(role)
        try:
            clean_user_id = _validate_user_id(user_id)
        except ValueError:
            return None
        with self._connection.transaction():
            cursor = self._connection.execute(
                "UPDATE users SET role = %s WHERE id = %s",
                (valid_role, clean_user_id),
            )
            if not cursor.rowcount or cursor.rowcount == 0:
                return None
        return self.get_user_by_id(clean_user_id)

    def update_user_tier(self, user_id: str, tier: str) -> User | None:
        valid_tier = validate_user_tier(tier)
        try:
            clean_user_id = _validate_user_id(user_id)
        except ValueError:
            return None
        with self._connection.transaction():
            cursor = self._connection.execute(
                "UPDATE users SET tier = %s WHERE id = %s",
                (valid_tier, clean_user_id),
            )
            if not cursor.rowcount or cursor.rowcount == 0:
                return None
        return self.get_user_by_id(clean_user_id)

    def increment_user_token_version(self, user_id: str) -> User | None:
        try:
            clean_user_id = _validate_user_id(user_id)
        except ValueError:
            return None
        with self._connection.transaction():
            cursor = self._connection.execute(
                "UPDATE users SET token_version = token_version + 1 WHERE id = %s",
                (clean_user_id,),
            )
            if not cursor.rowcount or cursor.rowcount == 0:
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
        with self._connection.transaction():
            cursor = self._connection.execute(
                "UPDATE users SET display_name = %s WHERE id = %s",
                (clean_display_name, clean_user_id),
            )
            if not cursor.rowcount or cursor.rowcount == 0:
                return None
        return self.get_user_by_id(clean_user_id)

    def list_reading_goals(self, user_id: str) -> list[ReadingGoal]:
        clean_user_id = _validate_user_id(user_id)
        rows = self._connection.execute(
            f"{_READING_GOAL_SELECT} WHERE user_id = %s ORDER BY year DESC",
            (clean_user_id,),
        ).fetchall()
        return [_reading_goal_from_row(row) for row in rows]

    def get_reading_goal(self, user_id: str, year: int) -> ReadingGoal | None:
        clean_user_id = _validate_user_id(user_id)
        valid_year = validate_goal_year(year)
        row = self._connection.execute(
            f"{_READING_GOAL_SELECT} WHERE user_id = %s AND year = %s",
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
        with self._connection.transaction():
            if valid_books is None and valid_pages is None and valid_listening is None:
                self._connection.execute(
                    "DELETE FROM reading_goals WHERE user_id = %s AND year = %s",
                    (clean_user_id, valid_year),
                )
                return None

            self._ensure_user(clean_user_id)
            self._connection.execute(
                """
                INSERT INTO reading_goals (
                    user_id, year, target_books, target_pages, target_listening_minutes
                )
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT(user_id, year) DO UPDATE SET
                    target_books = EXCLUDED.target_books,
                    target_pages = EXCLUDED.target_pages,
                    target_listening_minutes = EXCLUDED.target_listening_minutes,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (clean_user_id, valid_year, valid_books, valid_pages, valid_listening),
            )
        return self.get_reading_goal(clean_user_id, valid_year)

    def delete_reading_goal(self, user_id: str, year: int) -> bool:
        clean_user_id = _validate_user_id(user_id)
        valid_year = validate_goal_year(year)
        with self._connection.transaction():
            cursor = self._connection.execute(
                "DELETE FROM reading_goals WHERE user_id = %s AND year = %s",
                (clean_user_id, valid_year),
            )
            return bool(cursor.rowcount and cursor.rowcount > 0)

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
            WHERE us.user_id = %s
            GROUP BY us.id
            ORDER BY LOWER(us.name) ASC, us.id ASC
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

        with self._connection.transaction():
            self._ensure_user(clean_user_id)
            count_row = self._connection.execute(
                "SELECT COUNT(*) AS cnt FROM user_shelves WHERE user_id = %s",
                (clean_user_id,),
            ).fetchone()
            if count_row is not None and int(count_row["cnt"]) >= MAX_SHELVES_PER_USER:
                raise ValueError(
                    f"Maximum of {MAX_SHELVES_PER_USER} custom shelves per user reached."
                )
            try:
                row = self._connection.execute(
                    """
                    INSERT INTO user_shelves (user_id, name, slug, color)
                    VALUES (%s, %s, %s, %s)
                    RETURNING id, user_id, name, slug, color, created_at, 0 AS book_count
                    """,
                    (clean_user_id, valid_name, slug, valid_color),
                ).fetchone()
            except _unique_violation_exceptions() as exc:
                raise ShelfAlreadyExistsError(
                    f"A shelf named {valid_name!r} already exists."
                ) from exc
        if row is None:
            raise RuntimeError("Created shelf could not be loaded.")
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

        with self._connection.transaction():
            existing = self._connection.execute(
                "SELECT id FROM user_shelves WHERE user_id = %s AND id = %s",
                (clean_user_id, shelf_id),
            ).fetchone()
            if existing is None:
                return None

            if updates:
                assignments = ", ".join(f"{col} = %s" for col in updates)
                try:
                    self._connection.execute(
                        f"UPDATE user_shelves SET {assignments} WHERE user_id = %s AND id = %s",
                        tuple([*updates.values(), clean_user_id, shelf_id]),
                    )
                except _unique_violation_exceptions() as exc:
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
                WHERE us.user_id = %s AND us.id = %s
                GROUP BY us.id
                """,
                (clean_user_id, shelf_id),
            ).fetchone()
        return _shelf_from_row(row) if row is not None else None

    def delete_shelf(self, user_id: str, shelf_id: int) -> bool:
        clean_user_id = _validate_user_id(user_id)
        if not _is_positive_id(shelf_id):
            return False
        with self._connection.transaction():
            cursor = self._connection.execute(
                "DELETE FROM user_shelves WHERE user_id = %s AND id = %s",
                (clean_user_id, shelf_id),
            )
            return bool(cursor.rowcount and cursor.rowcount > 0)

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

        with self._connection.transaction():
            owner = self._connection.execute(
                "SELECT id FROM user_books WHERE user_id = %s AND id = %s",
                (clean_user_id, record_id),
            ).fetchone()
            if owner is None:
                return None

            if unique_ids:
                placeholders = ", ".join("%s" for _ in unique_ids)
                owned_rows = self._connection.execute(
                    f"SELECT id FROM user_shelves WHERE user_id = %s AND id IN ({placeholders})",
                    tuple([clean_user_id, *unique_ids]),
                ).fetchall()
                owned_ids = {int(row["id"]) for row in owned_rows}
                missing = [sid for sid in unique_ids if sid not in owned_ids]
                if missing:
                    raise ValueError(f"Unknown shelf ID(s): {missing}.")

            self._connection.execute(
                "DELETE FROM user_book_shelves WHERE user_book_id = %s",
                (record_id,),
            )
            if unique_ids:
                with self._connection.cursor() as cursor:
                    cursor.executemany(
                        "INSERT INTO user_book_shelves (user_book_id, shelf_id) VALUES (%s, %s)",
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
            "SELECT id FROM user_books WHERE user_id = %s AND id = %s",
            (clean_user_id, record_id),
        ).fetchone()
        if owner is None:
            return None
        rows = self._connection.execute(
            f"{_BOOK_QUOTE_SELECT} WHERE user_book_id = %s ORDER BY id DESC",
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
        with self._connection.transaction():
            owner = self._connection.execute(
                "SELECT id FROM user_books WHERE user_id = %s AND id = %s",
                (clean_user_id, record_id),
            ).fetchone()
            if owner is None:
                return None
            row = self._connection.execute(
                """
                INSERT INTO book_quotes (user_book_id, quote_text, page_number, chapter, note)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id, user_book_id, quote_text, page_number, chapter, note, created_at
                """,
                (record_id, valid_text, valid_page, valid_chapter, valid_note),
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
        with self._connection.transaction():
            owner = self._connection.execute(
                "SELECT id FROM user_books WHERE user_id = %s AND id = %s",
                (clean_user_id, record_id),
            ).fetchone()
            if owner is None:
                return 0
            with self._connection.cursor() as cursor:
                cursor.executemany(
                    """
                    INSERT INTO book_quotes (user_book_id, quote_text, page_number, chapter, note)
                    VALUES (%s, %s, %s, %s, %s)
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
        with self._connection.transaction():
            cursor = self._connection.execute(
                """
                DELETE FROM book_quotes
                WHERE id = %s
                  AND user_book_id = %s
                  AND EXISTS (
                      SELECT 1 FROM user_books ub
                      WHERE ub.id = book_quotes.user_book_id
                        AND ub.user_id = %s
                  )
                """,
                (quote_id, record_id, clean_user_id),
            )
            return bool(cursor.rowcount and cursor.rowcount > 0)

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
            WHERE ub.user_id = %s
            ORDER BY rs.session_date DESC, rs.id DESC
            """,
            (clean_user_id,),
        ).fetchall()
        sessions_by_record: dict[int, list[ReadingSession]] = {}
        for row in session_rows:
            session = _reading_session_from_row(row)
            sessions_by_record.setdefault(session.user_book_id, []).append(session)

        override_rows = self._connection.execute(
            f"{_EDITION_OVERRIDE_SELECT} WHERE user_id = %s ORDER BY book_id ASC",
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
            WHERE ub.user_id = %s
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
        with self._connection.transaction():
            existing = self._connection.execute(
                "SELECT id FROM users WHERE id = %s",
                (clean_user_id,),
            ).fetchone()
            if existing is None:
                return False

            private_books = self._connection.execute(
                """
                SELECT id, work_id
                FROM books_catalog
                WHERE isbn IS NULL AND created_by_user_id = %s
                """,
                (clean_user_id,),
            ).fetchall()

            cursor = self._connection.execute(
                "DELETE FROM users WHERE id = %s",
                (clean_user_id,),
            )
            if not cursor.rowcount or cursor.rowcount == 0:
                return False

            candidate_work_ids: set[int] = set()
            for book_row in private_books:
                book_id = int(book_row["id"])
                self._connection.execute(
                    """
                    DELETE FROM books_catalog
                    WHERE id = %s
                      AND isbn IS NULL
                      AND NOT EXISTS (SELECT 1 FROM user_books WHERE book_id = %s)
                    """,
                    (book_id, book_id),
                )
                if book_row["work_id"] is not None:
                    candidate_work_ids.add(int(book_row["work_id"]))

            for work_id in candidate_work_ids:
                self._connection.execute(
                    """
                    DELETE FROM works
                    WHERE id = %s
                      AND NOT EXISTS (SELECT 1 FROM books_catalog WHERE work_id = %s)
                    """,
                    (work_id, work_id),
                )
        return True
