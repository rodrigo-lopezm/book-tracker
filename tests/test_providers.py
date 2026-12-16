from collections.abc import Iterator

import httpx
import pytest

from src.core.errors import ProviderUnavailableError
from src.core.interfaces import BookProvider
from src.core.models import Book
from src.core.providers import FallbackBookProvider
from src.infrastructure.database import CachedBookProvider, SQLiteBookRepository
from src.infrastructure.google_books import GoogleBooksClient
from src.infrastructure.open_library import OpenLibraryClient

VALID_ISBN10 = "0441172717"
VALID_ISBN13 = "9780441172719"
INVALID_ISBN = "1234567890"


class RecordingProvider(BookProvider):
    def __init__(self, book: Book | None) -> None:
        self.book = book
        self.requested_isbns: list[str] = []

    def get_by_isbn(self, isbn: str) -> Book | None:
        self.requested_isbns.append(isbn)
        return self.book


@pytest.fixture
def repository() -> Iterator[SQLiteBookRepository]:
    with SQLiteBookRepository(":memory:") as store:
        yield store


def test_fallback_provider_rejects_invalid_isbn_without_calling_providers() -> None:
    first = RecordingProvider(Book(isbn=VALID_ISBN13, title="Dune"))
    second = RecordingProvider(Book(isbn=VALID_ISBN13, title="Dune"))
    provider = FallbackBookProvider([first, second])

    assert provider.get_by_isbn(INVALID_ISBN) is None
    assert first.requested_isbns == []
    assert second.requested_isbns == []


def test_fallback_provider_returns_none_for_empty_provider_list() -> None:
    assert FallbackBookProvider([]).get_by_isbn(VALID_ISBN13) is None


def test_fallback_provider_short_circuits_on_first_hit() -> None:
    expected = Book(isbn=VALID_ISBN13, title="Dune (Primary)")
    first = RecordingProvider(expected)
    second = RecordingProvider(Book(isbn=VALID_ISBN13, title="Dune (Secondary)"))
    providers_list = [first, second]
    provider = FallbackBookProvider(providers_list)
    providers_list.clear()

    assert provider.get_by_isbn(VALID_ISBN13) == expected
    assert first.requested_isbns == [VALID_ISBN13]
    assert second.requested_isbns == []


def test_fallback_provider_falls_back_to_second_provider_on_miss() -> None:
    expected = Book(isbn=VALID_ISBN13, title="Dune (Fallback)")
    first = RecordingProvider(None)
    second = RecordingProvider(expected)
    provider = FallbackBookProvider([first, second])

    assert provider.get_by_isbn(VALID_ISBN13) == expected
    assert first.requested_isbns == [VALID_ISBN13]
    assert second.requested_isbns == [VALID_ISBN13]


def test_fallback_provider_returns_none_when_all_providers_miss() -> None:
    first = RecordingProvider(None)
    second = RecordingProvider(None)
    provider = FallbackBookProvider([first, second])

    assert provider.get_by_isbn(VALID_ISBN13) is None
    assert first.requested_isbns == [VALID_ISBN13]
    assert second.requested_isbns == [VALID_ISBN13]


def test_fallback_provider_recovers_from_primary_outage_and_raises_when_all_fail() -> None:
    class FailingProvider(BookProvider):
        def __init__(self, msg: str) -> None:
            self.msg = msg
            self.calls = 0

        def get_by_isbn(self, isbn: str) -> Book | None:
            self.calls += 1
            raise ProviderUnavailableError(self.msg)

    expected = Book(isbn=VALID_ISBN13, title="Dune (Recovered)")
    primary_down = FailingProvider("Open Library HTTP 503")
    secondary_ok = RecordingProvider(expected)
    recovered = FallbackBookProvider([primary_down, secondary_ok]).get_by_isbn(VALID_ISBN13)
    assert recovered == expected
    assert primary_down.calls == 1
    assert secondary_ok.requested_isbns == [VALID_ISBN13]

    # Primary outage + secondary miss -> raises primary ProviderUnavailableError
    primary_fail = FailingProvider("Open Library timed out.")
    secondary_miss = RecordingProvider(None)
    with pytest.raises(ProviderUnavailableError, match="Open Library timed out."):
        FallbackBookProvider([primary_fail, secondary_miss]).get_by_isbn(VALID_ISBN13)

    # Both fail -> raises consolidated ProviderUnavailableError mentioning both
    both = FallbackBookProvider(
        [FailingProvider("Open Library HTTP 500"), FailingProvider("Google Books HTTP 429")]
    )
    with pytest.raises(
        ProviderUnavailableError, match="Open Library HTTP 500.*Google Books HTTP 429"
    ):
        both.get_by_isbn(VALID_ISBN13)


def test_cached_fallback_chain_checks_db_then_primary_then_secondary(
    repository: SQLiteBookRepository,
) -> None:
    fallback_book = Book(
        isbn=VALID_ISBN13,
        title="Dune",
        authors=["Frank Herbert"],
        genres=["Science Fiction"],
        publish_date="1965-08-01",
    )
    open_library = RecordingProvider(None)
    google_books = RecordingProvider(fallback_book)
    provider = CachedBookProvider(
        FallbackBookProvider([open_library, google_books]),
        repository,
    )

    assert provider.get_by_isbn(VALID_ISBN10) == fallback_book
    assert open_library.requested_isbns == [VALID_ISBN10]
    assert google_books.requested_isbns == [VALID_ISBN10]

    assert provider.get_by_isbn(VALID_ISBN13) == fallback_book
    assert open_library.requested_isbns == [VALID_ISBN10]
    assert google_books.requested_isbns == [VALID_ISBN10]


def test_open_library_and_google_books_produce_matching_normalized_fields(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("USER_AGENT", "BookTrackerTests/1.0 (test@example.com)")
    monkeypatch.delenv("GOOGLE_BOOKS_API_KEY", raising=False)

    def ol_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/isbn/{VALID_ISBN10}.json":
            return httpx.Response(
                200,
                json={
                    "title": "  Dune  ",
                    "publish_date": "August 1, 1965",
                    "authors": [{"key": "/authors/OL1A"}],
                    "subjects": ["Fiction", "Dark", "Science Fiction", "Protected DAISY"],
                    "languages": [{"key": "/languages/eng"}],
                    "publishers": ["Chilton Books"],
                },
            )
        if request.url.path == "/authors/OL1A.json":
            return httpx.Response(200, json={"name": "Herbert, Frank"})
        return httpx.Response(404)

    def gb_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "totalItems": 1,
                "items": [
                    {
                        "volumeInfo": {
                            "title": "Dune",
                            "authors": ["Frank Herbert"],
                            "publishedDate": "1965-08-01",
                            "language": "en-US",
                            "publisher": "  Chilton Books, ",
                            "categories": [
                                "Fiction / Science Fiction / Space Opera",
                                "Grim",
                            ],
                            "industryIdentifiers": [
                                {"type": "ISBN_13", "identifier": VALID_ISBN13}
                            ],
                        }
                    }
                ],
            },
        )

    ol_http = httpx.Client(
        transport=httpx.MockTransport(ol_handler),
        base_url=OpenLibraryClient.BASE_URL,
    )
    gb_http = httpx.Client(
        transport=httpx.MockTransport(gb_handler),
        base_url=GoogleBooksClient.BASE_URL,
    )
    try:
        ol_book = OpenLibraryClient(client=ol_http).get_by_isbn(VALID_ISBN10)
        gb_book = GoogleBooksClient(client=gb_http).get_by_isbn(VALID_ISBN13)
    finally:
        ol_http.close()
        gb_http.close()

    assert ol_book is not None
    assert gb_book is not None
    assert ol_book.source == "open_library"
    assert gb_book.source == "google_books"
    assert ol_book == Book(
        isbn=VALID_ISBN13,
        title="Dune",
        authors=["Frank Herbert"],
        genres=["Horror & Dark", "Science Fiction"],
        publish_date="1965-08-01",
        cover_url=None,
        language="en",
        publisher="Chilton Books",
        source="open_library",
    )
    assert gb_book == Book(
        isbn=VALID_ISBN13,
        title="Dune",
        authors=["Frank Herbert"],
        genres=["Horror & Dark", "Science Fiction"],
        publish_date="1965-08-01",
        cover_url=None,
        language="en",
        publisher="Chilton Books",
        source="google_books",
    )
