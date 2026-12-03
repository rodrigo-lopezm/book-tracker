import sqlite3
from collections.abc import Iterator

import pytest

from src.core.interfaces import BookProvider
from src.core.models import Book
from src.infrastructure.database import CachedBookProvider, SQLiteBookRepository

VALID_ISBN = "9780044403371"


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
    def __init__(self, book: Book) -> None:
        self.book = book
        self.requested_isbns: list[str] = []

    def get_by_isbn(self, isbn: str) -> Book | None:
        self.requested_isbns.append(isbn)
        return self.book


def test_cached_provider_uses_database_after_first_fetch(
    repository: SQLiteBookRepository,
) -> None:
    book = Book(isbn=VALID_ISBN, title="The Hobbit")
    source = StubProvider(book)
    provider = CachedBookProvider(source, repository)

    assert provider.get_by_isbn(VALID_ISBN) == book
    assert provider.get_by_isbn(VALID_ISBN) == book
    assert source.requested_isbns == [VALID_ISBN]


def test_cached_provider_rejects_invalid_isbn_without_source_call(
    repository: SQLiteBookRepository,
) -> None:
    source = StubProvider(Book(isbn=VALID_ISBN, title="The Hobbit"))
    provider = CachedBookProvider(source, repository)

    assert provider.get_by_isbn("9780000000000") is None
    assert source.requested_isbns == []
