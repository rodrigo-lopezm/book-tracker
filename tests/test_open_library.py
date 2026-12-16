"""Tests for OpenLibraryClient using httpx mock transports.

Following the project's guiding principles (simplicity first, minimal dependencies),
these tests use httpx's built-in MockTransport to simulate HTTP interactions with the
Open Library API without making actual network requests or requiring external mocking suites.
"""

import httpx
import pytest

from src.core.errors import ConfigurationError, ProviderUnavailableError
from src.core.models import Book
from src.infrastructure.open_library import (
    COVER_SIZE,
    COVERS_URL,
    DEFAULT_USER_AGENT,
    OpenLibraryClient,
)

VALID_ISBN13 = "9780044403371"
FORMATTED_ISBN13 = "978-0-04-440337-1"
VALID_ISBN10 = "0441172717"
INVALID_ISBN = "1234567890"  # Invalid checksum
TEST_USER_AGENT = "BookTrackerTests/1.0 (test@example.com)"


@pytest.fixture(autouse=True)
def set_valid_user_agent(monkeypatch):
    """Ensure a valid User-Agent is set in the environment by default for tests."""
    monkeypatch.setenv("USER_AGENT", TEST_USER_AGENT)


def build_mock_client(handler) -> httpx.Client:
    """Helper to create a httpx.Client configured with MockTransport and base_url."""
    return httpx.Client(
        transport=httpx.MockTransport(handler),
        base_url=OpenLibraryClient.BASE_URL,
    )


# ============================================================================
# 1. Initialization and Configuration Tests
# ============================================================================


def test_init_raises_error_when_user_agent_unconfigured(monkeypatch):
    """OpenLibraryClient must fail to initialize if USER_AGENT is not configured."""
    monkeypatch.delenv("USER_AGENT", raising=False)
    with pytest.raises(ConfigurationError, match="User-Agent header is not configured"):
        OpenLibraryClient()


def test_init_raises_error_when_user_agent_is_default(monkeypatch):
    """OpenLibraryClient must fail to initialize if USER_AGENT equals DEFAULT_USER_AGENT."""
    monkeypatch.setenv("USER_AGENT", DEFAULT_USER_AGENT)
    with pytest.raises(ValueError, match="User-Agent header is not configured"):
        OpenLibraryClient()


def test_init_succeeds_with_configured_user_agent():
    """OpenLibraryClient initializes properly when a valid USER_AGENT is provided."""
    client = OpenLibraryClient()
    assert client.client.headers["user-agent"] == TEST_USER_AGENT


def test_init_uses_injected_client():
    """OpenLibraryClient should use the custom httpx.Client passed into the constructor."""
    custom_client = httpx.Client(base_url=OpenLibraryClient.BASE_URL)
    ol_client = OpenLibraryClient(client=custom_client)
    assert ol_client.client is custom_client


# ============================================================================
# 2. ISBN Pre-Validation Tests
# ============================================================================


def test_get_by_isbn_invalid_isbn_returns_none_without_network_call():
    """An invalid ISBN must return None immediately without making an HTTP request."""
    request_made = False

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal request_made
        request_made = True
        return httpx.Response(200, json={})

    client = OpenLibraryClient(client=build_mock_client(handler))
    result = client.get_by_isbn(INVALID_ISBN)

    assert result is None
    assert not request_made


# ============================================================================
# 3. Successful Book Lookup Tests
# ============================================================================


def test_get_by_isbn_success_full_data():
    """Successful retrieval with full metadata (title, author, subjects, cover)."""
    requested_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        if request.url.path == f"/isbn/{VALID_ISBN13}.json":
            return httpx.Response(
                200,
                json={
                    "title": "The Fellowship of the Ring",
                    "publish_date": "1954",
                    "authors": [{"key": "/authors/OL26320A"}],
                    "subjects": ["Fantasy", "Adventure"],
                    "covers": [12345],
                    "works": [{"key": "/works/OL27448W"}],
                    "languages": [{"key": "/languages/eng"}],
                    "publishers": ["George Allen & Unwin,"],
                },
            )
        if request.url.path == "/authors/OL26320A.json":
            return httpx.Response(200, json={"name": "J. R. R. Tolkien"})
        return httpx.Response(404)

    client = OpenLibraryClient(client=build_mock_client(handler))
    book = client.get_by_isbn(VALID_ISBN13)

    assert isinstance(book, Book)
    assert book.isbn == VALID_ISBN13
    assert book.title == "The Fellowship of the Ring"
    assert book.publish_date == "1954"
    assert book.authors == ["J. R. R. Tolkien"]
    assert book.genres == ["Fantasy"]
    assert book.work_id == "openlibrary:/works/OL27448W"
    assert book.language == "en"
    assert book.publisher == "George Allen & Unwin"
    assert book.cover_url == f"{COVERS_URL}/12345-{COVER_SIZE}.jpg"
    assert len(requested_urls) == 2


def test_get_by_isbn_cleans_formatted_isbn():
    """Hyphenated or spaced ISBNs are cleaned before dispatching the request."""
    captured_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_paths.append(request.url.path)
        if request.url.path == f"/isbn/{VALID_ISBN13}.json":
            return httpx.Response(200, json={"title": "Test Book", "authors": []})
        return httpx.Response(404)

    client = OpenLibraryClient(client=build_mock_client(handler))
    book = client.get_by_isbn(FORMATTED_ISBN13)

    assert book is not None
    assert book.isbn == VALID_ISBN13
    assert captured_paths == [f"/isbn/{VALID_ISBN13}.json"]


def test_get_by_isbn_success_isbn10():
    """Supports valid 10-digit ISBNs and canonicalizes returned Book.isbn to ISBN-13."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/isbn/{VALID_ISBN10}.json":
            return httpx.Response(
                200,
                json={
                    "title": "  Dune  ",
                    "publish_date": "August 1, 1965",
                    "authors": [{"key": "/authors/OL1A"}],
                    "subjects": ["Protected DAISY", "Fiction", "Dark", "Science Fiction"],
                },
            )
        if request.url.path == "/authors/OL1A.json":
            return httpx.Response(200, json={"name": "Herbert, Frank"})
        return httpx.Response(404)

    client = OpenLibraryClient(client=build_mock_client(handler))
    book = client.get_by_isbn(VALID_ISBN10)

    assert book is not None
    assert book.isbn == "9780441172719"
    assert book.title == "Dune"
    assert book.authors == ["Frank Herbert"]
    assert book.publish_date == "1965-08-01"
    assert book.genres == ["Horror & Dark", "Science Fiction"]


# ============================================================================
# 4. Cover ID Handling Tests
# ============================================================================


def test_get_by_isbn_ignores_negative_one_cover_id():
    """Open Library uses -1 to designate 'no cover'; the first positive ID must be chosen."""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "title": "Cover Test",
                "covers": [-1, 998877],
                "authors": [],
            },
        )

    client = OpenLibraryClient(client=build_mock_client(handler))
    book = client.get_by_isbn(VALID_ISBN13)

    assert book is not None
    assert book.cover_url == f"{COVERS_URL}/998877-{COVER_SIZE}.jpg"


def test_get_by_isbn_no_positive_covers_yields_none():
    """When covers list is empty or contains only -1, cover_url must be None."""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"title": "No Cover", "covers": [-1], "authors": []},
        )

    client = OpenLibraryClient(client=build_mock_client(handler))
    book = client.get_by_isbn(VALID_ISBN13)

    assert book is not None
    assert book.cover_url is None


def test_get_by_isbn_missing_covers_key_yields_none():
    """When 'covers' key is absent from response, cover_url must be None."""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"title": "No Covers Key", "authors": []})

    client = OpenLibraryClient(client=build_mock_client(handler))
    book = client.get_by_isbn(VALID_ISBN13)

    assert book is not None
    assert book.cover_url is None


# ============================================================================
# 5. Author Name Resolution Tests
# ============================================================================


def test_author_name_successful_resolution():
    """_author_name fetches and returns author name from author key endpoint."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/authors/OL12345A.json":
            return httpx.Response(200, json={"name": "George Orwell"})
        return httpx.Response(404)

    client = OpenLibraryClient(client=build_mock_client(handler))
    author_name = client._author_name("/authors/OL12345A")

    assert author_name == "George Orwell"


def test_author_name_http_error_returns_none():
    """_author_name returns None and does not raise when lookup returns HTTP error."""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="Internal Server Error")

    client = OpenLibraryClient(client=build_mock_client(handler))
    author_name = client._author_name("/authors/OL12345A")

    assert author_name is None


def test_author_name_invalid_json_returns_none():
    """_author_name returns None when the response body is not valid JSON."""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"invalid json")

    client = OpenLibraryClient(client=build_mock_client(handler))
    author_name = client._author_name("/authors/OL12345A")

    assert author_name is None


def test_get_by_isbn_multiple_authors_resolved():
    """Multiple authors are all resolved into the authors list."""
    author_names = {
        "/authors/OL1A.json": "Neil Gaiman",
        "/authors/OL2A.json": "Terry Pratchett",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/isbn/{VALID_ISBN13}.json":
            return httpx.Response(
                200,
                json={
                    "title": "Good Omens",
                    "authors": [{"key": "/authors/OL1A"}, {"key": "/authors/OL2A"}],
                },
            )
        if request.url.path in author_names:
            return httpx.Response(200, json={"name": author_names[request.url.path]})
        return httpx.Response(404)

    client = OpenLibraryClient(client=build_mock_client(handler))
    book = client.get_by_isbn(VALID_ISBN13)

    assert book is not None
    assert book.authors == ["Neil Gaiman", "Terry Pratchett"]


def test_get_by_isbn_failed_author_lookup_is_skipped():
    """If one author lookup fails, other resolved authors are retained without crashing."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/isbn/{VALID_ISBN13}.json":
            return httpx.Response(
                200,
                json={
                    "title": "Co-authored Book",
                    "authors": [{"key": "/authors/OL1A"}, {"key": "/authors/OL_FAIL"}],
                },
            )
        if request.url.path == "/authors/OL1A.json":
            return httpx.Response(200, json={"name": "Known Author"})
        if request.url.path == "/authors/OL_FAIL.json":
            return httpx.Response(404)
        return httpx.Response(404)

    client = OpenLibraryClient(client=build_mock_client(handler))
    book = client.get_by_isbn(VALID_ISBN13)

    assert book is not None
    assert book.authors == ["Known Author"]


def test_get_by_isbn_missing_title_defaults_to_unknown():
    """When title is not present in response, it defaults to 'Unknown title'."""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"authors": []})

    client = OpenLibraryClient(client=build_mock_client(handler))
    book = client.get_by_isbn(VALID_ISBN13)

    assert book is not None
    assert book.title == "Unknown title"


# ============================================================================
# 6. HTTP Error Handling in get_by_isbn
# ============================================================================


def test_get_by_isbn_not_found_404_returns_none():
    """HTTP 404 from Open Library returns None."""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "notfound"})

    client = OpenLibraryClient(client=build_mock_client(handler))
    book = client.get_by_isbn(VALID_ISBN13)

    assert book is None


def test_get_by_isbn_server_error_500_raises_provider_unavailable():
    """HTTP 500 server error raises ProviderUnavailableError with status details."""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="Internal Server Error")

    client = OpenLibraryClient(client=build_mock_client(handler))
    with pytest.raises(ProviderUnavailableError, match="HTTP 500") as exc_info:
        client.get_by_isbn(VALID_ISBN13)
    assert exc_info.value.provider == "open_library"
    assert exc_info.value.status_code == 500


def test_get_by_isbn_connection_error_raises_provider_unavailable():
    """httpx.ConnectError is mapped to ProviderUnavailableError."""

    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Network unreachable")

    client = OpenLibraryClient(client=build_mock_client(handler))
    with pytest.raises(ProviderUnavailableError, match="could not be reached"):
        client.get_by_isbn(VALID_ISBN13)


def test_get_by_isbn_timeout_raises_provider_unavailable():
    """httpx.TimeoutException is mapped to ProviderUnavailableError."""

    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("Connection timed out")

    client = OpenLibraryClient(client=build_mock_client(handler))
    with pytest.raises(ProviderUnavailableError, match="timed out"):
        client.get_by_isbn(VALID_ISBN13)


def test_get_by_isbn_malformed_json_raises_provider_unavailable():
    """Invalid JSON response raises ProviderUnavailableError."""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>Internal Error</html>")

    client = OpenLibraryClient(client=build_mock_client(handler))
    with pytest.raises(ProviderUnavailableError, match="unexpected response"):
        client.get_by_isbn(VALID_ISBN13)


def test_get_by_isbn_non_dict_json_raises_provider_unavailable():
    """Non-object JSON payloads raise ProviderUnavailableError instead of AttributeError."""

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=["unexpected", "list"])

    client = OpenLibraryClient(client=build_mock_client(handler))
    with pytest.raises(ProviderUnavailableError, match="unexpected response"):
        client.get_by_isbn(VALID_ISBN13)


def test_get_by_isbn_ignores_malformed_author_and_cover_entries():
    """Malformed author dicts, covers, works, languages, and publishers are skipped cleanly."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/isbn/{VALID_ISBN13}.json":
            return httpx.Response(
                200,
                json={
                    "title": "Resilient Book",
                    "authors": ["not-a-dict", {"missing_key": 1}, {"key": "/authors/OL1A"}],
                    "covers": [True, "bad", -1, 42],
                    "subjects": ["Fantasy", 123, None],
                    "works": ["bad-entry", {}],
                    "languages": [123, {"missing": "key"}],
                    "publishers": [456, "   "],
                },
            )
        if request.url.path == "/authors/OL1A.json":
            return httpx.Response(200, json={"name": "Known Author"})
        return httpx.Response(404)

    client = OpenLibraryClient(client=build_mock_client(handler))
    book = client.get_by_isbn(VALID_ISBN13)

    assert book is not None
    assert book.authors == ["Known Author"]
    assert book.cover_url == f"{COVERS_URL}/42-{COVER_SIZE}.jpg"
    assert book.genres == ["Fantasy"]
    assert book.work_id is None
    assert book.language is None
    assert book.publisher is None


def test_context_manager_closes_only_owned_client():
    """Closing OpenLibraryClient closes its own httpx.Client, not an injected one."""
    with OpenLibraryClient() as owned:
        assert not owned.client.is_closed
    assert owned.client.is_closed

    injected = httpx.Client(base_url=OpenLibraryClient.BASE_URL)
    try:
        with OpenLibraryClient(client=injected) as wrapper:
            assert not wrapper.client.is_closed
        assert not injected.is_closed
    finally:
        injected.close()


@pytest.mark.parametrize(
    "unsafe_key",
    [
        "https://evil.example.com/steal",
        "//evil.example.com/steal",
        "/authors/../works/OL1W",
        "/works/OL1W",
        "",
    ],
)
def test_author_name_rejects_non_author_or_external_keys(unsafe_key: str):
    """_author_name must not make outbound requests for unexpected or external author keys."""
    requested_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_urls.append(str(request.url))
        return httpx.Response(200, json={"name": "Should Not Be Fetched"})

    client = OpenLibraryClient(client=build_mock_client(handler))
    assert client._author_name(unsafe_key) is None
    assert requested_urls == []


def test_open_library_rejects_whitespace_padded_default_user_agent(monkeypatch):
    monkeypatch.setenv("USER_AGENT", "  BookTracker/1.0 (unconfigured@example.com)  ")
    with pytest.raises(ConfigurationError):
        OpenLibraryClient()


@pytest.mark.parametrize(
    ("physical_format", "expected_format"),
    [
        ("Mass Market Paperback", "paperback"),
        ("Hardcover", "hardcover"),
        ("Electronic resource", "ebook"),
        ("Audio CD", "audiobook"),
        ("Spiral-bound", "other"),
        ("Unknown Binding", None),
    ],
)
def test_get_by_isbn_extracts_and_normalizes_physical_format(
    physical_format: str,
    expected_format: str | None,
):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/isbn/{VALID_ISBN13}.json":
            return httpx.Response(
                200,
                json={
                    "title": "The Hobbit",
                    "authors": [],
                    "physical_format": physical_format,
                    "number_of_pages": 310,
                },
            )
        return httpx.Response(404)

    client = OpenLibraryClient(client=build_mock_client(handler))
    book = client.get_by_isbn(VALID_ISBN13)

    assert book is not None
    assert book.format == expected_format
    assert book.page_count == 310
    assert book.source == "open_library"
