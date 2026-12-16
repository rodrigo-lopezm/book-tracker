"""Tests for GoogleBooksClient using httpx mock transports."""

import logging

import httpx
import pytest

from src.core.errors import ProviderUnavailableError
from src.core.models import Book
from src.infrastructure.google_books import GoogleBooksClient

VALID_ISBN13 = "9780044403371"
FORMATTED_ISBN13 = "978-0-04-440337-1"
VALID_ISBN10 = "0441172717"
CANONICAL_DUNE_ISBN13 = "9780441172719"
INVALID_ISBN = "1234567890"


@pytest.fixture(autouse=True)
def clear_google_books_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure tests do not accidentally read a developer's local GOOGLE_BOOKS_API_KEY."""
    monkeypatch.delenv("GOOGLE_BOOKS_API_KEY", raising=False)


def build_mock_client(handler) -> httpx.Client:
    return httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url=GoogleBooksClient.BASE_URL,
    )


def test_init_works_without_api_key_and_omits_key_header() -> None:
    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(200, json={"totalItems": 0})

    client = GoogleBooksClient(client=build_mock_client(handler))
    assert client.get_by_isbn(VALID_ISBN13) is None
    assert len(captured_requests) == 1
    assert dict(captured_requests[0].url.params) == {"q": f"isbn:{VALID_ISBN13}"}
    assert "x-goog-api-key" not in captured_requests[0].headers


def test_init_reads_optional_api_key_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_BOOKS_API_KEY", "  test-api-key  ")
    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(200, json={"totalItems": 0})

    client = GoogleBooksClient(client=build_mock_client(handler))
    assert client.get_by_isbn(VALID_ISBN13) is None
    assert len(captured_requests) == 1
    assert dict(captured_requests[0].url.params) == {"q": f"isbn:{VALID_ISBN13}"}
    assert captured_requests[0].headers["x-goog-api-key"] == "test-api-key"


def test_init_ignores_blank_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_BOOKS_API_KEY", "   ")
    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(200, json={"totalItems": 0})

    client = GoogleBooksClient(client=build_mock_client(handler))
    assert client.get_by_isbn(VALID_ISBN13) is None
    assert len(captured_requests) == 1
    assert "x-goog-api-key" not in captured_requests[0].headers


def test_init_explicit_api_key_overrides_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_BOOKS_API_KEY", "env-key")
    captured_requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        return httpx.Response(200, json={"totalItems": 0})

    client = GoogleBooksClient(client=build_mock_client(handler), api_key="explicit-key")
    assert client.get_by_isbn(VALID_ISBN13) is None
    assert len(captured_requests) == 1
    assert captured_requests[0].headers["x-goog-api-key"] == "explicit-key"


def test_context_manager_closes_only_owned_client() -> None:
    with GoogleBooksClient() as owned:
        assert not owned.client.is_closed
    assert owned.client.is_closed

    injected = httpx.Client(base_url=GoogleBooksClient.BASE_URL)
    try:
        with GoogleBooksClient(client=injected) as wrapper:
            assert not wrapper.client.is_closed
        assert not injected.is_closed
    finally:
        injected.close()


def test_get_by_isbn_invalid_isbn_returns_none_without_network_call() -> None:
    request_made = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal request_made
        request_made = True
        return httpx.Response(200, json={})

    client = GoogleBooksClient(client=build_mock_client(handler))
    assert client.get_by_isbn(INVALID_ISBN) is None
    assert not request_made


def test_get_by_isbn_success_normalizes_metadata_and_upgrades_cover_url() -> None:
    captured_urls: list[httpx.URL] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_urls.append(request.url)
        return httpx.Response(
            200,
            json={
                "totalItems": 1,
                "items": [
                    {
                        "volumeInfo": {
                            "title": "  Dune  ",
                            "authors": ["Herbert, Frank", "Frank Herbert"],
                            "publishedDate": "1965-08-01",
                            "language": "en-US",
                            "publisher": "  Chilton Books, ",
                            "categories": [
                                "Fiction / Science Fiction / General",
                                "Protected DAISY",
                            ],
                            "industryIdentifiers": [
                                {"type": "ISBN_10", "identifier": VALID_ISBN10},
                                {"type": "ISBN_13", "identifier": CANONICAL_DUNE_ISBN13},
                            ],
                            "imageLinks": {
                                "thumbnail": "http://books.google.com/books/content?id=123&zoom=1"
                            },
                        }
                    }
                ],
            },
        )

    client = GoogleBooksClient(client=build_mock_client(handler))
    book = client.get_by_isbn("044-117 271-7")

    assert book == Book(
        isbn=CANONICAL_DUNE_ISBN13,
        title="Dune",
        authors=["Frank Herbert"],
        genres=["Science Fiction"],
        publish_date="1965-08-01",
        cover_url="https://books.google.com/books/content?id=123&zoom=1",
        language="en",
        publisher="Chilton Books",
        source="google_books",
    )
    assert len(captured_urls) == 1
    assert captured_urls[0].path == "/books/v1/volumes"
    assert dict(captured_urls[0].params) == {"q": f"isbn:{VALID_ISBN10}"}


def test_get_by_isbn_prefers_volume_matching_requested_isbn() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "totalItems": 2,
                "items": [
                    {
                        "volumeInfo": {
                            "title": "Unrelated Edition",
                            "industryIdentifiers": [
                                {"type": "ISBN_13", "identifier": VALID_ISBN13}
                            ],
                        }
                    },
                    {
                        "volumeInfo": {
                            "title": "Dune",
                            "authors": ["Frank Herbert"],
                            "pageCount": 412,
                            "industryIdentifiers": [
                                {"type": "ISBN_10", "identifier": VALID_ISBN10}
                            ],
                        }
                    },
                ],
            },
        )

    client = GoogleBooksClient(client=build_mock_client(handler))
    book = client.get_by_isbn(CANONICAL_DUNE_ISBN13)

    assert book is not None
    assert book.isbn == CANONICAL_DUNE_ISBN13
    assert book.title == "Dune"
    assert book.authors == ["Frank Herbert"]
    assert book.page_count == 412
    assert book.source == "google_books"


def test_get_by_isbn_falls_back_to_small_thumbnail_and_unknown_title() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "totalItems": 1,
                "items": [
                    {
                        "volumeInfo": {
                            "title": "   ",
                            "imageLinks": {
                                "smallThumbnail": "https://books.google.com/small.jpg",
                            },
                        }
                    }
                ],
            },
        )

    client = GoogleBooksClient(client=build_mock_client(handler))
    book = client.get_by_isbn(FORMATTED_ISBN13)

    assert book == Book(
        isbn=VALID_ISBN13,
        title="Unknown title",
        authors=[],
        genres=[],
        publish_date=None,
        cover_url="https://books.google.com/small.jpg",
        source="google_books",
    )


def test_get_by_isbn_ignores_malformed_nested_fields() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "totalItems": 2,
                "items": [
                    "not-a-dict",
                    {
                        "volumeInfo": {
                            "title": "Resilient Volume",
                            "authors": ["Tolkien, J. R. R.", 42, None],
                            "categories": ["Fantasy", 123],
                            "publishedDate": 1937,
                            "imageLinks": {"thumbnail": 999},
                        }
                    },
                ],
            },
        )

    client = GoogleBooksClient(client=build_mock_client(handler))
    book = client.get_by_isbn(VALID_ISBN13)

    assert book == Book(
        isbn=VALID_ISBN13,
        title="Resilient Volume",
        authors=["J. R. R. Tolkien"],
        genres=["Fantasy"],
        publish_date=None,
        cover_url=None,
        source="google_books",
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"totalItems": 0},
        {"totalItems": 0, "items": []},
        {"totalItems": 1, "items": ["bad-entry", {"volumeInfo": "not-a-dict"}]},
    ],
)
def test_get_by_isbn_empty_or_unmatched_json_returns_none(payload) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=payload)

    client = GoogleBooksClient(client=build_mock_client(handler))
    assert client.get_by_isbn(VALID_ISBN13) is None


def test_get_by_isbn_non_object_json_raises_provider_unavailable() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=["unexpected", "list"])

    client = GoogleBooksClient(client=build_mock_client(handler))
    with pytest.raises(ProviderUnavailableError, match="unexpected response"):
        client.get_by_isbn(VALID_ISBN13)


def test_get_by_isbn_404_returns_none() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="not found")

    client = GoogleBooksClient(client=build_mock_client(handler))
    assert client.get_by_isbn(VALID_ISBN13) is None


@pytest.mark.parametrize("status_code", [429, 500])
def test_get_by_isbn_http_error_raises_provider_unavailable(status_code: int) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, text="error")

    client = GoogleBooksClient(client=build_mock_client(handler))
    with pytest.raises(ProviderUnavailableError, match=f"HTTP {status_code}") as exc_info:
        client.get_by_isbn(VALID_ISBN13)
    assert exc_info.value.provider == "google_books"
    assert exc_info.value.status_code == status_code


@pytest.mark.parametrize(
    "error",
    [httpx.ConnectError("Network unreachable"), httpx.TimeoutException("Timed out")],
)
def test_get_by_isbn_network_errors_raise_provider_unavailable(error: httpx.HTTPError) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise error

    client = GoogleBooksClient(client=build_mock_client(handler))
    with pytest.raises(ProviderUnavailableError):
        client.get_by_isbn(VALID_ISBN13)


def test_get_by_isbn_malformed_json_raises_provider_unavailable() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>Error</html>")

    client = GoogleBooksClient(client=build_mock_client(handler))
    with pytest.raises(ProviderUnavailableError, match="unexpected response"):
        client.get_by_isbn(VALID_ISBN13)


def test_get_by_isbn_does_not_leak_api_key_in_error_logs(caplog: pytest.LogCaptureFixture) -> None:
    secret_key = "SUPER_SECRET_TEST_KEY"

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="Internal Server Error")

    client = GoogleBooksClient(client=build_mock_client(handler), api_key=secret_key)
    with caplog.at_level(logging.DEBUG), pytest.raises(ProviderUnavailableError) as exc_info:
        client.get_by_isbn(VALID_ISBN13)

    assert secret_key not in caplog.text
    assert secret_key not in str(exc_info.value)


def test_get_by_isbn_normalizes_publish_date_and_multi_genre_categories() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "totalItems": 1,
                "items": [
                    {
                        "volumeInfo": {
                            "title": "The Blade Itself",
                            "authors": ["Abercrombie, Joe"],
                            "publishedDate": "May 2006",
                            "categories": ["Fiction / Dark Fantasy / Grimdark"],
                        }
                    }
                ],
            },
        )

    client = GoogleBooksClient(client=build_mock_client(handler))
    book = client.get_by_isbn(VALID_ISBN13)

    assert book == Book(
        isbn=VALID_ISBN13,
        title="The Blade Itself",
        authors=["Joe Abercrombie"],
        genres=["Fantasy", "Horror & Dark"],
        publish_date="2006-05",
        cover_url=None,
        source="google_books",
    )


def test_get_by_isbn_drops_invalid_calendar_publish_date() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "totalItems": 1,
                "items": [
                    {
                        "volumeInfo": {
                            "title": "Bad Date Book",
                            "publishedDate": "2024-02-30",
                        }
                    }
                ],
            },
        )

    client = GoogleBooksClient(client=build_mock_client(handler))
    book = client.get_by_isbn(VALID_ISBN13)

    assert book is not None
    assert book.publish_date is None


def test_get_by_isbn_rejects_volume_with_conflicting_isbn_identifiers() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "totalItems": 1,
                "items": [
                    {
                        "volumeInfo": {
                            "title": "Wrong Book Returned By Fuzzy Search",
                            "authors": ["Wrong Author"],
                            "industryIdentifiers": [
                                {"type": "ISBN_13", "identifier": VALID_ISBN13}
                            ],
                        }
                    }
                ],
            },
        )

    client = GoogleBooksClient(client=build_mock_client(handler))
    assert client.get_by_isbn(CANONICAL_DUNE_ISBN13) is None


def test_get_by_isbn_skips_malformed_industry_identifier_entries() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "totalItems": 1,
                "items": [
                    {
                        "volumeInfo": {
                            "title": "Dune",
                            "authors": ["Frank Herbert"],
                            "industryIdentifiers": [
                                "not-a-dict",
                                {"type": "OTHER", "identifier": 12345},
                                {"type": "ISBN_13", "identifier": CANONICAL_DUNE_ISBN13},
                            ],
                        }
                    }
                ],
            },
        )

    client = GoogleBooksClient(client=build_mock_client(handler))
    book = client.get_by_isbn(CANONICAL_DUNE_ISBN13)

    assert book is not None
    assert book.isbn == CANONICAL_DUNE_ISBN13
    assert book.title == "Dune"
