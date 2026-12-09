import json
import sqlite3
from pathlib import Path
from types import TracebackType
from typing import Self, cast

from src.core.interfaces import BookProvider
from src.core.models import Book
from src.core.utils import clean_isbn, to_isbn13, validate_isbn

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
    status TEXT,
    rating INTEGER,
    rereads INTEGER NOT NULL DEFAULT 0 CHECK (rereads >= 0),
    notes TEXT,
    read_date TEXT
);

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
        status: str | None = None,
        rating: int | None = None,
        rereads: int = 0,
        notes: str | None = None,
        read_date: str | None = None,
    ) -> int:
        if not user_id.strip():
            raise ValueError("user_id must not be empty.")

        with self._connection:
            cursor = self._connection.execute(
                """
                INSERT INTO user_books (
                    user_id, book_id, status, rating, rereads, notes, read_date
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, book_id, status, rating, rereads, notes, read_date),
            )

        if cursor.lastrowid is None:
            raise sqlite3.IntegrityError("User book insert did not return a row ID.")
        return cursor.lastrowid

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
