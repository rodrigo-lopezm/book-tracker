import json
import sqlite3
from pathlib import Path
from types import TracebackType
from typing import Self, cast

from src.core.interfaces import BookProvider
from src.core.models import Book, ReadingStatus, UserBook
from src.core.utils import clean_isbn, to_isbn13, validate_isbn
from src.core.validators import (
    validate_rating,
    validate_read_date,
    validate_reading_status,
    validate_rereads,
)

DEFAULT_DATABASE_PATH = Path("data") / "books.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS books_catalog (
    id INTEGER PRIMARY KEY,
    isbn TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    authors TEXT NOT NULL,
    genres TEXT,
    publish_date TEXT,
    cover_url TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_books (
    id INTEGER PRIMARY KEY,
    user_id TEXT NOT NULL,
    book_id INTEGER NOT NULL REFERENCES books_catalog(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'to_read',
    rating INTEGER CHECK (rating IS NULL OR (rating BETWEEN 1 AND 5)),
    rereads INTEGER NOT NULL DEFAULT 0 CHECK (rereads >= 0),
    notes TEXT,
    read_date TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_user_books_user_book ON user_books(user_id, book_id);
CREATE INDEX IF NOT EXISTS idx_user_books_user_id ON user_books(user_id);
CREATE INDEX IF NOT EXISTS idx_user_books_book_id ON user_books(book_id);
CREATE INDEX IF NOT EXISTS idx_user_books_rating ON user_books(rating);

CREATE VIRTUAL TABLE IF NOT EXISTS books_catalog_fts
USING fts5(title, content='books_catalog', content_rowid='id');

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

_USER_BOOK_SELECT = """
SELECT user_books.id AS user_book_id,
       user_books.user_id,
       user_books.status,
       user_books.rating,
       user_books.rereads,
       user_books.notes,
       user_books.read_date,
       books_catalog.isbn,
       books_catalog.title,
       books_catalog.authors,
       books_catalog.genres,
       books_catalog.publish_date,
       books_catalog.cover_url
FROM user_books
JOIN books_catalog ON books_catalog.id = user_books.book_id
"""


def _decode_authors(value: str) -> list[str | None]:
    authors = json.loads(value)
    if not isinstance(authors, list) or any(
        author is not None and not isinstance(author, str) for author in authors
    ):
        raise ValueError("Invalid authors data stored in the book catalog.")
    return cast(list[str | None], authors)


def _decode_genres(value: str | None) -> list[str] | None:
    if value is None:
        return None

    genres = json.loads(value)
    if not isinstance(genres, list) or any(not isinstance(genre, str) for genre in genres):
        raise ValueError("Invalid genres data stored in the book catalog.")
    return cast(list[str], genres)


def _book_from_row(row: sqlite3.Row) -> Book:
    return Book(
        isbn=row["isbn"],
        title=row["title"],
        authors=_decode_authors(row["authors"]),
        genres=_decode_genres(row["genres"]),
        publish_date=row["publish_date"],
        cover_url=row["cover_url"],
    )


def _user_book_from_row(row: sqlite3.Row) -> UserBook:
    return UserBook(
        id=int(row["user_book_id"]),
        user_id=row["user_id"],
        book=_book_from_row(row),
        status=validate_reading_status(row["status"]),
        rating=validate_rating(row["rating"]),
        rereads=validate_rereads(row["rereads"]),
        notes=row["notes"],
        read_date=row["read_date"],
    )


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
) -> tuple[str, ReadingStatus, int | None, int, str | None, str | None]:
    clean_user_id = _validate_user_id(user_id)
    validated_status = validate_reading_status(status)
    validated_rating = validate_rating(rating)
    validated_rereads = validate_rereads(rereads)
    if notes is not None and not isinstance(notes, str):
        raise ValueError("Notes must be a string or None.")
    clean_notes = notes.strip() or None if notes is not None else None
    validated_read_date = validate_read_date(read_date)
    return (
        clean_user_id,
        validated_status,
        validated_rating,
        validated_rereads,
        clean_notes,
        validated_read_date,
    )


class SQLiteBookRepository:
    def __init__(self, database_path: str | Path = DEFAULT_DATABASE_PATH) -> None:
        self.database_path = str(database_path)
        if self.database_path != ":memory:":
            Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)

        self._connection = sqlite3.connect(self.database_path)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.executescript(_SCHEMA)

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

    def get_book_by_isbn(self, isbn: str) -> Book | None:
        if not validate_isbn(isbn):
            return None

        canonical_isbn = to_isbn13(isbn)
        row = self._connection.execute(
            "SELECT isbn, title, authors, genres, publish_date, cover_url "
            "FROM books_catalog WHERE isbn = ?",
            (canonical_isbn,),
        ).fetchone()
        return _book_from_row(row) if row is not None else None

    def save_book(self, book: Book) -> int:
        if not validate_isbn(book.isbn):
            raise ValueError("Cannot save a book with an invalid ISBN.")

        canonical_isbn = to_isbn13(book.isbn)
        authors = json.dumps(book.authors, ensure_ascii=False)
        genres = json.dumps(book.genres, ensure_ascii=False) if book.genres is not None else None

        with self._connection:
            self._connection.execute(
                """
                INSERT INTO books_catalog (
                    isbn, title, authors, genres, publish_date, cover_url
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(isbn) DO NOTHING
                """,
                (
                    canonical_isbn,
                    book.title,
                    authors,
                    genres,
                    book.publish_date,
                    book.cover_url,
                ),
            )
            row = self._connection.execute(
                "SELECT id FROM books_catalog WHERE isbn = ?",
                (canonical_isbn,),
            ).fetchone()

        if row is None:
            raise sqlite3.IntegrityError("Book insert completed without a catalog row.")
        return int(row["id"])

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

        with self._connection:
            cursor = self._connection.execute(
                """
                INSERT INTO user_books (
                    user_id, book_id, status, rating, rereads, notes, read_date
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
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
    ) -> int:
        (
            clean_user_id,
            validated_status,
            validated_rating,
            validated_rereads,
            clean_notes,
            validated_read_date,
        ) = _validate_user_book_fields(user_id, status, rating, rereads, notes, read_date)

        with self._connection:
            self._connection.execute(
                """
                INSERT INTO user_books (
                    user_id, book_id, status, rating, rereads, notes, read_date
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, book_id) DO UPDATE SET
                    status = excluded.status,
                    rating = excluded.rating,
                    rereads = excluded.rereads,
                    notes = excluded.notes,
                    read_date = excluded.read_date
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
            )
            row = self._connection.execute(
                "SELECT id FROM user_books WHERE user_id = ? AND book_id = ?",
                (clean_user_id, book_id),
            ).fetchone()

        if row is None:
            raise sqlite3.IntegrityError("User book save completed without a record row.")
        return int(row["id"])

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

    def search_by_title(self, query: str) -> list[Book]:
        query = query.strip()
        if not query:
            return []

        escaped_query = query.replace('"', '""')
        fts_query = f'"{escaped_query}"'
        rows = self._connection.execute(
            """
            SELECT books_catalog.isbn, books_catalog.title, books_catalog.authors,
                   books_catalog.genres, books_catalog.publish_date, books_catalog.cover_url
            FROM books_catalog_fts
            JOIN books_catalog ON books_catalog.id = books_catalog_fts.rowid
            WHERE books_catalog_fts MATCH ?
            ORDER BY rank
            """,
            (fts_query,),
        ).fetchall()
        return [_book_from_row(row) for row in rows]


class CachedBookProvider(BookProvider):
    def __init__(self, source: BookProvider, repository: SQLiteBookRepository) -> None:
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
        if not validate_isbn(book.isbn) or to_isbn13(book.isbn) != canonical_isbn:
            raise ValueError("Book provider returned a book with a mismatched ISBN.")

        self._repository.save_book(book)
        cached_book = self._repository.get_book_by_isbn(canonical_isbn)
        if cached_book is None:
            raise sqlite3.IntegrityError("Saved book could not be read from the catalog.")
        return cached_book
