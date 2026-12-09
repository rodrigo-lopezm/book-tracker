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


def test_add_user_book_validates_user_id_and_rereads_constraint(
    repository: SQLiteBookRepository,
) -> None:
    book_id = repository.save_book(Book(isbn=VALID_ISBN, title="The Hobbit"))

    with pytest.raises(ValueError, match="user_id must not be empty"):
        repository.add_user_book(user_id="   ", book_id=book_id)

    with pytest.raises(sqlite3.IntegrityError):
        repository.add_user_book(user_id="local", book_id=book_id, rereads=-1)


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
