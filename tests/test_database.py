import sqlite3
from collections.abc import Iterator

import pytest

from src.core.interfaces import BookProvider
from src.core.models import Book, UserBook
from src.infrastructure.database import CachedBookProvider, SQLiteBookRepository

VALID_ISBN = "9780044403371"
SECOND_ISBN = "9780441172719"


@pytest.fixture
def repository() -> Iterator[SQLiteBookRepository]:
    store = SQLiteBookRepository(":memory:")
    try:
        yield store
    finally:
        store.close()


def test_book_round_trip_preserves_catalog_fields(repository: SQLiteBookRepository) -> None:
    book = Book(
        isbn=VALID_ISBN,
        title="The Hobbit",
        authors=["J. R. R. Tolkien"],
        genres=["Fantasy"],
        publish_date="1937",
        cover_url="https://example.test/cover.jpg",
    )

    repository.save_book(book)

    assert repository.get_book_by_isbn(VALID_ISBN) == book


def test_invalid_isbn_is_not_queried_or_saved(repository: SQLiteBookRepository) -> None:
    assert repository.get_book_by_isbn("9780000000000") is None
    with pytest.raises(ValueError, match="invalid ISBN"):
        repository.save_book(Book(isbn="9780000000000", title="Invalid"))


def test_save_book_is_idempotent_for_duplicate_isbn(repository: SQLiteBookRepository) -> None:
    first = Book(isbn=VALID_ISBN, title="Original title")
    duplicate = Book(isbn=VALID_ISBN, title="Replacement title")

    first_id = repository.save_book(first)
    duplicate_id = repository.save_book(duplicate)

    assert duplicate_id == first_id
    assert repository.get_book_by_isbn(VALID_ISBN) == first


def test_title_search_uses_fts5_and_treats_query_as_literal(
    repository: SQLiteBookRepository,
) -> None:
    book = Book(isbn=VALID_ISBN, title="The Hobbit")
    repository.save_book(book)

    assert repository.search_by_title("Hobbit") == [book]
    assert repository.search_by_title('" OR *') == []


def test_user_books_require_an_existing_catalog_book(repository: SQLiteBookRepository) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        repository.add_user_book(user_id="local", book_id=12345)

    book_id = repository.save_book(Book(isbn=VALID_ISBN, title="The Hobbit"))
    user_book_id = repository.add_user_book(
        user_id="local",
        book_id=book_id,
        rereads=0,
    )

    assert user_book_id > 0


class StubProvider(BookProvider):
    def __init__(self, book: Book | None) -> None:
        self.book = book
        self.requested_isbns: list[str] = []

    def get_by_isbn(self, isbn: str) -> Book | None:
        self.requested_isbns.append(isbn)
        return self.book


def test_book_round_trip_preserves_none_genres(repository: SQLiteBookRepository) -> None:
    book = Book(isbn=VALID_ISBN, title="The Hobbit", genres=None)

    repository.save_book(book)

    assert repository.get_book_by_isbn(VALID_ISBN) == book


def test_title_search_returns_empty_for_blank_query(repository: SQLiteBookRepository) -> None:
    repository.save_book(Book(isbn=VALID_ISBN, title="The Hobbit"))

    assert repository.search_by_title("   ") == []


def test_add_user_book_enforces_domain_validation_and_uniqueness(
    repository: SQLiteBookRepository,
) -> None:
    book_id = repository.save_book(Book(isbn=VALID_ISBN, title="The Hobbit"))

    with pytest.raises(ValueError, match="user_id must not be empty"):
        repository.add_user_book(user_id="   ", book_id=book_id)

    with pytest.raises(ValueError, match="Invalid reading status"):
        repository.add_user_book(user_id="local", book_id=book_id, status="finished")

    with pytest.raises(ValueError, match="Rating must be an integer"):
        repository.add_user_book(user_id="local", book_id=book_id, rating=6)

    with pytest.raises(ValueError, match="Rereads must be a non-negative integer"):
        repository.add_user_book(user_id="local", book_id=book_id, rereads=-1)

    with pytest.raises(ValueError, match="Invalid read date"):
        repository.add_user_book(user_id="local", book_id=book_id, read_date="2024-02-30")

    repository.add_user_book(user_id="local", book_id=book_id)
    with pytest.raises(sqlite3.IntegrityError):
        repository.add_user_book(user_id="local", book_id=book_id)


def test_save_user_book_upserts_existing_record_and_normalizes_fields(
    repository: SQLiteBookRepository,
) -> None:
    book = Book(isbn="044-117 271-7", title="Dune", authors=["Frank Herbert"])
    book_id = repository.save_book(book)

    first_id = repository.save_user_book(
        user_id=" local ",
        book_id=book_id,
        status=" Reading ",
        rating=None,
        rereads=0,
        notes="   ",
        read_date="",
    )
    second_id = repository.save_user_book(
        user_id="local",
        book_id=book_id,
        status="Completed",
        rating=5,
        rereads=2,
        notes="  Desert classic  ",
        read_date="August 1, 2025",
    )

    assert second_id == first_id
    record = repository.get_user_book_by_isbn("local", "0441172717")
    assert record == UserBook(
        id=first_id,
        user_id="local",
        book=Book(isbn=SECOND_ISBN, title="Dune", authors=["Frank Herbert"]),
        status="completed",
        rating=5,
        rereads=2,
        notes="Desert classic",
        read_date="2025-08-01",
    )
    assert repository.get_user_book_by_isbn("local", SECOND_ISBN) == record


def test_get_user_book_by_isbn_handles_invalid_and_missing_records(
    repository: SQLiteBookRepository,
) -> None:
    assert repository.get_user_book_by_isbn("local", "not-an-isbn") is None
    assert repository.get_user_book_by_isbn("local", VALID_ISBN) is None

    with pytest.raises(ValueError, match="user_id must not be empty"):
        repository.get_user_book_by_isbn("  ", VALID_ISBN)


def test_list_user_books_orders_by_title_and_isolates_users(
    repository: SQLiteBookRepository,
) -> None:
    hobbit = Book(isbn=VALID_ISBN, title="The Hobbit", authors=["J. R. R. Tolkien"])
    dune = Book(isbn=SECOND_ISBN, title="Dune", authors=["Frank Herbert"])
    hobbit_id = repository.save_book(hobbit)
    dune_id = repository.save_book(dune)

    hobbit_record_id = repository.save_user_book(
        user_id="local",
        book_id=hobbit_id,
        status="completed",
        rating=5,
    )
    dune_record_id = repository.save_user_book(
        user_id="local",
        book_id=dune_id,
        status="to_read",
    )
    repository.save_user_book(
        user_id="other-user",
        book_id=hobbit_id,
        status="abandoned",
        rating=2,
    )

    local_books = repository.list_user_books("local")
    assert local_books == [
        UserBook(id=dune_record_id, user_id="local", book=dune, status="to_read"),
        UserBook(id=hobbit_record_id, user_id="local", book=hobbit, status="completed", rating=5),
    ]
    assert repository.get_user_book_by_isbn("other-user", VALID_ISBN) is not None
    assert repository.get_user_book_by_isbn("other-user", SECOND_ISBN) is None

    with pytest.raises(ValueError, match="user_id must not be empty"):
        repository.list_user_books("")


def test_repository_upgrades_legacy_milestone3_schema_with_unique_upsert(tmp_path) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    with conn:
        conn.executescript(
            """
            CREATE TABLE books_catalog (
                id INTEGER PRIMARY KEY,
                isbn TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                authors TEXT NOT NULL,
                genres TEXT,
                publish_date TEXT,
                cover_url TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE user_books (
                id INTEGER PRIMARY KEY,
                user_id TEXT NOT NULL,
                book_id INTEGER NOT NULL REFERENCES books_catalog(id) ON DELETE CASCADE,
                status TEXT,
                rating INTEGER,
                rereads INTEGER NOT NULL DEFAULT 0 CHECK (rereads >= 0),
                notes TEXT,
                read_date TEXT
            );
            """
        )
    conn.close()

    with SQLiteBookRepository(db_path) as repo:
        book_id = repo.save_book(Book(isbn=VALID_ISBN, title="The Hobbit"))
        first_id = repo.save_user_book("local", book_id, status="to_read")
        second_id = repo.save_user_book("local", book_id, status="completed", rating=4)
        record = repo.get_user_book_by_isbn("local", VALID_ISBN)

    assert second_id == first_id
    assert record is not None
    assert record.status == "completed"
    assert record.rating == 4


def test_cached_provider_uses_database_after_first_fetch(
    repository: SQLiteBookRepository,
) -> None:
    book = Book(isbn=VALID_ISBN, title="The Hobbit")
    source = StubProvider(book)
    provider = CachedBookProvider(source, repository)

    assert provider.get_by_isbn(VALID_ISBN) == book
    assert provider.get_by_isbn("978-0-04-440337-1") == book
    assert source.requested_isbns == [VALID_ISBN]


def test_cached_provider_rejects_invalid_isbn_without_source_call(
    repository: SQLiteBookRepository,
) -> None:
    source = StubProvider(Book(isbn=VALID_ISBN, title="The Hobbit"))
    provider = CachedBookProvider(source, repository)

    assert provider.get_by_isbn("9780000000000") is None
    assert source.requested_isbns == []


def test_cached_provider_returns_none_when_source_misses(
    repository: SQLiteBookRepository,
) -> None:
    source = StubProvider(None)
    provider = CachedBookProvider(source, repository)

    assert provider.get_by_isbn(VALID_ISBN) is None
    assert repository.get_book_by_isbn(VALID_ISBN) is None


def test_cached_provider_raises_on_mismatched_isbn_from_source(
    repository: SQLiteBookRepository,
) -> None:
    mismatched_book = Book(isbn="0441172717", title="Dune")
    source = StubProvider(mismatched_book)
    provider = CachedBookProvider(source, repository)

    with pytest.raises(ValueError, match="mismatched ISBN"):
        provider.get_by_isbn(VALID_ISBN)
    assert repository.get_book_by_isbn(VALID_ISBN) is None


def test_repository_canonicalizes_isbn10_and_isbn13_to_same_row(
    repository: SQLiteBookRepository,
) -> None:
    isbn10_book = Book(isbn="044-117 271-7", title="Dune")
    isbn13_book = Book(isbn="9780441172719", title="Dune (duplicate)")

    first_id = repository.save_book(isbn10_book)
    second_id = repository.save_book(isbn13_book)

    assert second_id == first_id
    stored = repository.get_book_by_isbn("0441172717")
    assert stored == Book(isbn="9780441172719", title="Dune")
    assert repository.get_book_by_isbn("9780441172719") == stored


def test_cached_provider_matches_isbn10_query_with_isbn13_provider_response(
    repository: SQLiteBookRepository,
) -> None:
    provider_book = Book(isbn="9780441172719", title="Dune")
    source = StubProvider(provider_book)
    provider = CachedBookProvider(source, repository)

    first_result = provider.get_by_isbn("044-117 271-7")
    second_result = provider.get_by_isbn("978-0-441-17271-9")

    assert first_result == provider_book
    assert second_result == provider_book
    assert source.requested_isbns == ["0441172717"]
