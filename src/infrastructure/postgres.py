from __future__ import annotations

import json
import threading
from collections.abc import Mapping
from types import TracebackType
from typing import Any, Self

import psycopg
from psycopg.rows import dict_row

from src.core.interfaces import DEFAULT_PAGE_LIMIT, UNSET, _UnsetType
from src.core.models import Book, UserBook, Work, WorkRanking
from src.core.normalizers import (
    build_work_match_key,
    normalize_authors,
    normalize_genre_filter,
    normalize_language,
    normalize_literary_form,
    normalize_publish_date,
    normalize_publisher,
    normalize_title,
    normalize_work_key,
)
from src.core.utils import to_isbn13, validate_isbn
from src.core.validators import validate_book_format, validate_rating, validate_reading_status
from src.infrastructure.database import (
    _BOOK_SELECT,
    _USER_BOOK_SELECT,
    _WORK_SELECT,
    _book_from_row,
    _decode_authors,
    _decode_genres,
    _earliest_publish_date,
    _escape_like_pattern,
    _merge_genres,
    _user_book_from_row,
    _validate_pagination,
    _validate_user_book_fields,
    _validate_user_book_patch_fields,
    _validate_user_id,
    _work_from_row,
)

_INITIALIZED_POSTGRES_DSNS: set[str] = set()
_INITIALIZED_POSTGRES_DSNS_LOCK = threading.Lock()


def _reset_initialized_dsns() -> None:
    with _INITIALIZED_POSTGRES_DSNS_LOCK:
        _INITIALIZED_POSTGRES_DSNS.clear()


_POSTGRES_SCHEMA_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS works (
        id SERIAL PRIMARY KEY,
        external_key TEXT UNIQUE,
        match_key TEXT NOT NULL DEFAULT '',
        canonical_title TEXT NOT NULL,
        authors JSONB NOT NULL DEFAULT '[]'::jsonb,
        genres JSONB NOT NULL DEFAULT '[]'::jsonb,
        first_publish_date TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_works_match_key ON works(match_key)",
    """
    CREATE TABLE IF NOT EXISTS books_catalog (
        id SERIAL PRIMARY KEY,
        isbn TEXT NOT NULL UNIQUE,
        work_id INTEGER REFERENCES works(id),
        title TEXT NOT NULL,
        authors JSONB NOT NULL DEFAULT '[]'::jsonb,
        genres JSONB,
        publish_date TEXT,
        literary_form TEXT,
        format TEXT CHECK (
            format IS NULL OR format IN ('Paperback', 'Hardcover', 'E-book', 'Audiobook', 'Other')
        ),
        language TEXT,
        publisher TEXT,
        cover_url TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    "ALTER TABLE books_catalog ADD COLUMN IF NOT EXISTS literary_form TEXT",
    (
        "ALTER TABLE books_catalog ADD COLUMN IF NOT EXISTS format TEXT CHECK ("
        "format IS NULL OR format IN ('Paperback', 'Hardcover', 'E-book', 'Audiobook', 'Other')"
        ")"
    ),
    "CREATE INDEX IF NOT EXISTS idx_books_catalog_work_id ON books_catalog(work_id)",
    """
    CREATE TABLE IF NOT EXISTS user_books (
        id SERIAL PRIMARY KEY,
        user_id TEXT NOT NULL,
        book_id INTEGER NOT NULL REFERENCES books_catalog(id) ON DELETE CASCADE,
        status TEXT NOT NULL DEFAULT 'to_read',
        rating INTEGER CHECK (rating IS NULL OR (rating BETWEEN 1 AND 5)),
        rereads INTEGER NOT NULL DEFAULT 0 CHECK (rereads >= 0),
        notes TEXT,
        read_date TEXT
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_user_books_user_book ON user_books(user_id, book_id)",
    "CREATE INDEX IF NOT EXISTS idx_user_books_user_id ON user_books(user_id)",
    "CREATE INDEX IF NOT EXISTS idx_user_books_book_id ON user_books(book_id)",
    "CREATE INDEX IF NOT EXISTS idx_user_books_rating ON user_books(rating)",
)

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
        "books_catalog.publish_date ASC NULLS LAST, "
        "LOWER(books_catalog.title) ASC, user_books.id ASC"
    ),
    ("publish_date", "desc"): (
        "books_catalog.publish_date DESC NULLS LAST, "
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
       works.genres,
       works.first_publish_date,
       (
           SELECT COUNT(*)
           FROM books_catalog AS bc_all
           WHERE bc_all.work_id = works.id
       ) AS edition_count,
       COUNT(user_books.id) AS tracked_editions,
       MAX(user_books.rating) AS best_rating,
       AVG(user_books.rating) AS average_rating,
       COALESCE(SUM(user_books.rereads), 0) AS total_rereads,
       STRING_AGG(books_catalog.isbn, ',' ORDER BY books_catalog.isbn) AS tracked_isbns
FROM user_books
JOIN books_catalog ON books_catalog.id = user_books.book_id
JOIN works ON works.id = books_catalog.work_id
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
        if connection is not None:
            self._connection = connection
        elif dsn is not None and dsn.strip():
            clean_dsn = dsn.strip()
            self._connection = psycopg.connect(clean_dsn, row_factory=dict_row, autocommit=True)
        else:
            raise ValueError("PostgresBookRepository requires either a DSN or a connection.")

        if initialize_schema:
            if clean_dsn is None:
                self._initialize_schema()
            else:
                with _INITIALIZED_POSTGRES_DSNS_LOCK:
                    if clean_dsn not in _INITIALIZED_POSTGRES_DSNS:
                        self._initialize_schema()
                        _INITIALIZED_POSTGRES_DSNS.add(clean_dsn)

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

    def _enrich_work_row(
        self,
        row: Mapping[str, Any],
        *,
        authors: list[str] | None = None,
        genres: list[str] | None = None,
        publish_date: str | None = None,
        external_key: str | None = None,
        match_key: str | None = None,
    ) -> None:
        existing_authors = normalize_authors(_decode_authors(row["authors"]))
        merged_authors = normalize_authors(existing_authors + (authors or []))
        updated_authors = merged_authors if merged_authors else existing_authors

        existing_genres = _decode_genres(row["genres"])
        updated_genres = _merge_genres(existing_genres, genres)

        clean_existing_date = normalize_publish_date(row["first_publish_date"])
        clean_incoming_date = normalize_publish_date(publish_date)
        updated_date = _earliest_publish_date(clean_existing_date, clean_incoming_date)

        updated_external_key = row["external_key"] or normalize_work_key(external_key)
        updated_match_key = row["match_key"] or (match_key or "")

        self._connection.execute(
            """
            UPDATE works
            SET external_key = %s,
                match_key = %s,
                authors = %s::jsonb,
                genres = %s::jsonb,
                first_publish_date = %s
            WHERE id = %s
            """,
            (
                updated_external_key,
                updated_match_key,
                json.dumps(updated_authors, ensure_ascii=False),
                json.dumps(updated_genres, ensure_ascii=False),
                updated_date,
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
    ) -> int:
        clean_title = normalize_title(title)
        clean_external_key = normalize_work_key(external_key)
        clean_authors = normalize_authors(authors)
        clean_genres = _merge_genres(None, genres)
        clean_publish_date = normalize_publish_date(publish_date)
        match_key = build_work_match_key(clean_title, clean_authors)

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
                )
                return int(existing["id"])

        if match_key:
            existing = self._connection.execute(
                f"{_WORK_SELECT} WHERE match_key = %s ORDER BY id ASC LIMIT 1",
                (match_key,),
            ).fetchone()
            if existing is not None:
                self._enrich_work_row(
                    existing,
                    authors=clean_authors,
                    genres=clean_genres,
                    publish_date=clean_publish_date,
                    external_key=clean_external_key if existing["external_key"] is None else None,
                )
                return int(existing["id"])

        inserted = self._connection.execute(
            """
            INSERT INTO works (
                external_key, match_key, canonical_title, authors, genres, first_publish_date
            )
            VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s)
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
                )
                return int(existing["id"])
        if inserted is None:
            raise RuntimeError("Work insert did not return a row ID.")
        return int(inserted["id"])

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
        if not validate_isbn(book.isbn):
            raise ValueError("Cannot save a book with an invalid ISBN.")

        canonical_isbn = to_isbn13(book.isbn)
        authors_json = json.dumps(book.authors, ensure_ascii=False)
        genres_json = (
            json.dumps(book.genres, ensure_ascii=False) if book.genres is not None else None
        )
        literary_form = normalize_literary_form(book.literary_form)
        book_format = validate_book_format(book.format)
        language = normalize_language(book.language)
        publisher = normalize_publisher(book.publisher)

        with self._connection.transaction():
            existing_row = self._connection.execute(
                "SELECT id FROM books_catalog WHERE isbn = %s",
                (canonical_isbn,),
            ).fetchone()
            if existing_row is not None:
                return int(existing_row["id"])

            work_db_id = self._resolve_or_create_work(
                title=book.title,
                authors=book.authors,
                genres=book.genres,
                publish_date=book.publish_date,
                external_key=book.work_id,
            )
            self._connection.execute(
                """
                INSERT INTO books_catalog (
                    isbn, work_id, title, authors, genres, publish_date,
                    literary_form, format, language, publisher, cover_url
                )
                VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s, %s, %s, %s)
                ON CONFLICT(isbn) DO NOTHING
                """,
                (
                    canonical_isbn,
                    work_db_id,
                    book.title,
                    authors_json,
                    genres_json,
                    book.publish_date,
                    literary_form,
                    book_format,
                    language,
                    publisher,
                    book.cover_url,
                ),
            )
            row = self._connection.execute(
                "SELECT id FROM books_catalog WHERE isbn = %s",
                (canonical_isbn,),
            ).fetchone()

        if row is None:
            raise RuntimeError("Book insert completed without a catalog row.")
        return int(row["id"])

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
                   works.authors, works.genres, works.first_publish_date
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
        limit: int = DEFAULT_PAGE_LIMIT,
        offset: int = 0,
    ) -> tuple[list[Work], int]:
        valid_limit, valid_offset = _validate_pagination(limit, offset)
        conditions: list[str] = []
        params: list[object] = []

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

    def get_work_editions(self, work_id: int) -> list[Book]:
        rows = self._connection.execute(
            f"{_BOOK_SELECT} "
            "WHERE books_catalog.work_id = %s "
            "ORDER BY books_catalog.language ASC NULLS LAST, books_catalog.isbn ASC",
            (work_id,),
        ).fetchall()
        return [_book_from_row(row) for row in rows]

    def link_edition_to_work(self, isbn: str, target_work_id: int) -> None:
        if not validate_isbn(isbn):
            raise ValueError("Cannot link an invalid ISBN.")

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
            )

    def merge_works(self, source_work_id: int, target_work_id: int) -> Work:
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
    ) -> int:
        (
            clean_user_id,
            validated_status,
            validated_rating,
            validated_rereads,
            clean_notes,
            validated_read_date,
        ) = _validate_user_book_fields(user_id, status, rating, rereads, notes, read_date)

        with self._connection.transaction():
            row = self._connection.execute(
                """
                INSERT INTO user_books (
                    user_id, book_id, status, rating, rereads, notes, read_date
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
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
    ) -> int:
        (
            clean_user_id,
            validated_status,
            validated_rating,
            validated_rereads,
            clean_notes,
            validated_read_date,
        ) = _validate_user_book_fields(user_id, status, rating, rereads, notes, read_date)

        with self._connection.transaction():
            row = self._connection.execute(
                """
                INSERT INTO user_books (
                    user_id, book_id, status, rating, rereads, notes, read_date
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT(user_id, book_id) DO UPDATE SET
                    status = EXCLUDED.status,
                    rating = EXCLUDED.rating,
                    rereads = EXCLUDED.rereads,
                    notes = EXCLUDED.notes,
                    read_date = EXCLUDED.read_date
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
                ),
            ).fetchone()

        if row is None:
            raise RuntimeError("User book save completed without a record row.")
        return int(row["id"])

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
    ) -> UserBook | None:
        (
            clean_user_id,
            validated_status,
            validated_rating,
            validated_rereads,
            clean_notes,
            validated_read_date,
        ) = _validate_user_book_fields(user_id, status, rating, rereads, notes, read_date)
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
                    read_date = %s
                WHERE user_id = %s
                  AND book_id = (SELECT id FROM books_catalog WHERE isbn = %s)
                """,
                (
                    validated_status,
                    validated_rating,
                    validated_rereads,
                    clean_notes,
                    validated_read_date,
                    clean_user_id,
                    canonical_isbn,
                ),
            )
            if cursor.rowcount == 0:
                return None

        return self.get_user_book_by_isbn(clean_user_id, canonical_isbn)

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
    ) -> UserBook | None:
        clean_user_id, updates = _validate_user_book_patch_fields(
            user_id,
            status=status,
            rating=rating,
            rereads=rereads,
            notes=notes,
            read_date=read_date,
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

    def delete_user_book(self, user_id: str, isbn: str) -> bool:
        clean_user_id = _validate_user_id(user_id)
        if not validate_isbn(isbn):
            return False

        canonical_isbn = to_isbn13(isbn)
        with self._connection.transaction():
            cursor = self._connection.execute(
                """
                DELETE FROM user_books
                WHERE user_id = %s
                  AND book_id = (SELECT id FROM books_catalog WHERE isbn = %s)
                """,
                (clean_user_id, canonical_isbn),
            )
        return bool(cursor.rowcount and cursor.rowcount > 0)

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
            q_pattern = _escape_like_pattern(q.strip())
            conditions.append(
                "(books_catalog.title ILIKE %s ESCAPE '\\' "
                "OR EXISTS ("
                "SELECT 1 FROM jsonb_array_elements_text(books_catalog.authors) AS author_elem "
                "WHERE author_elem ILIKE %s ESCAPE '\\'"
                "))"
            )
            params.extend([q_pattern, q_pattern])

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
                    "books_catalog.genres IS NOT NULL "
                    "AND EXISTS ("
                    "SELECT 1 FROM jsonb_array_elements_text(books_catalog.genres) AS genre_elem "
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
            conditions.append("LOWER(books_catalog.language) = LOWER(%s)")
            params.append(target_language)

        if literary_form is not None and literary_form.strip():
            target_literary_form = normalize_literary_form(literary_form)
            if target_literary_form is None:
                impossible_match = True
            else:
                conditions.append("LOWER(books_catalog.literary_form) = LOWER(%s)")
                params.append(target_literary_form)

        if book_format is not None and book_format.strip():
            validated_format = validate_book_format(book_format)
            conditions.append("books_catalog.format = %s")
            params.append(validated_format)

        if impossible_match:
            return [], 0

        where_sql = " AND ".join(conditions)
        total_row = self._connection.execute(
            "SELECT COUNT(*) AS total "
            "FROM user_books "
            "JOIN books_catalog ON books_catalog.id = user_books.book_id "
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
            (clean_user_id,),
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
            (clean_user_id, valid_limit, valid_offset),
        ).fetchall()
        return [self._work_ranking_from_row(row) for row in rows], total
