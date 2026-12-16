from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.dependencies import (
    get_current_user_id,
    get_database_path,
    get_external_provider,
    get_repository,
)
from src.api.security import ApiSecurityConfig
from src.core.errors import ConfigurationError
from src.core.interfaces import BookProvider
from src.core.models import Book
from src.infrastructure.database import SQLiteBookRepository

DUNE_ISBN10 = "044-117 271-7"
DUNE_ISBN13 = "9780441172719"
NINETEEN_EIGHTY_FOUR_EN = "9780451524935"
NINETEEN_EIGHTY_FOUR_ES = "9788499890944"
HOBBIT_ISBN = "9780044403371"
EXTRA_ISBN = "9780804429573"


@pytest.fixture(autouse=True)
def _isolate_api_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in (
        "DATABASE_URL",
        "BOOK_TRACKER_DB_PATH",
        "CORS_ALLOWED_ORIGINS",
        "RATE_LIMIT_ENABLED",
        "RATE_LIMIT_DEFAULT",
        "RATE_LIMIT_WRITE",
        "TRUST_PROXY_HEADERS",
        "TRUSTED_PROXY_HOPS",
        "AUTH_ENABLED",
        "OFFICIAL_CLOUD_MODE",
        "JWT_SECRET",
        "JWT_EXPIRE_MINUTES",
        "COOKIE_SECURE",
        "COOKIE_SAMESITE",
        "FRONTEND_URL",
        "PUBLIC_API_URL",
        "ADMIN_EMAILS",
        "SUPPORTER_EMAILS",
        "GITHUB_CLIENT_ID",
        "GITHUB_CLIENT_SECRET",
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
        "CLOUD_FREE_MAX_BOOKS",
        "CLOUD_CONSENSUS_QUORUM",
        "CLOUD_SUPPORTER_URL",
    ):
        monkeypatch.delenv(var, raising=False)


class StubBookProvider(BookProvider):
    def __init__(self, books_by_isbn: dict[str, Book] | None = None) -> None:
        self._books = dict(books_by_isbn or {})
        self.calls: list[str] = []

    def get_by_isbn(self, isbn: str) -> Book | None:
        self.calls.append(isbn)
        return self._books.get(isbn)


@pytest.fixture
def api_context() -> Iterator[tuple[TestClient, SQLiteBookRepository, StubBookProvider]]:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    provider = StubBookProvider(
        {
            DUNE_ISBN13: Book(
                isbn=DUNE_ISBN10,
                title="  Dune  ",
                authors=["Herbert, Frank"],
                genres=["Protected DAISY", "Fiction", "Sci-Fi"],
                publish_date="August 1, 1965",
                work_id="/works/OL893415W",
                language="/languages/eng",
                publisher="Chilton Books,",
                cover_url="https://example.test/dune.jpg",
            ),
            NINETEEN_EIGHTY_FOUR_EN: Book(
                isbn=NINETEEN_EIGHTY_FOUR_EN,
                title="1984",
                authors=["George Orwell"],
                genres=["Science Fiction"],
                publish_date="1949",
                work_id="openlibrary:/works/OL1168083W",
                language="en",
                publisher="Signet Classics",
            ),
            NINETEEN_EIGHTY_FOUR_ES: Book(
                isbn=NINETEEN_EIGHTY_FOUR_ES,
                title="1984",
                authors=["George Orwell"],
                genres=["Classics"],
                publish_date="2013",
                work_id="openlibrary:/works/OL1168083W",
                language="es",
                publisher="Debolsillo",
            ),
        }
    )
    app = create_app()
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_external_provider] = lambda: provider
    app.dependency_overrides[get_current_user_id] = lambda: "local"

    with TestClient(app) as client:
        yield client, repository, provider

    repository.close()


def test_healthcheck_returns_ok(api_context) -> None:
    client, _, _ = api_context
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_books_crud_happy_path_and_isbn10_equivalence(api_context) -> None:
    client, repository, provider = api_context

    assert client.get("/api/books").json() == {
        "items": [],
        "total": 0,
        "limit": 20,
        "offset": 0,
    }

    # Create via ISBN-10 -> normalized to ISBN-13 and fetched once from provider
    create_response = client.post(
        "/api/books",
        json={
            "isbn": DUNE_ISBN10,
            "status": " Reading ",
            "rating": 5,
            "rereads": 1,
            "notes": "  Arrakis  ",
            "read_date": "August 1, 2025",
        },
    )
    assert create_response.status_code == 201
    created = create_response.json()
    assert created["user_id"] == "local"
    assert created["status"] == "reading"
    assert created["rating"] == 5
    assert created["rereads"] == 1
    assert created["notes"] == "Arrakis"
    assert created["read_date"] == "2025-08-01"
    assert created["book"] == {
        "isbn": DUNE_ISBN13,
        "title": "Dune",
        "authors": ["Frank Herbert"],
        "genres": ["Science Fiction"],
        "publish_date": "1965-08-01",
        "work_id": "openlibrary:/works/OL893415W",
        "cover_url": "https://example.test/dune.jpg",
        "literary_form": None,
        "format": None,
        "page_count": None,
        "duration_minutes": None,
        "language": "en",
        "publisher": "Chilton Books",
        "source": "manual",
        "created_by_user_id": None,
    }
    assert provider.calls == [DUNE_ISBN13]

    # Re-posting an already tracked ISBN returns 200 without hitting external provider again
    retrack = client.post(
        "/api/books",
        json={"isbn": DUNE_ISBN13, "status": "completed", "rating": 5, "rereads": 2},
    )
    assert retrack.status_code == 200
    assert retrack.json()["status"] == "completed"
    assert retrack.json()["rereads"] == 2
    assert provider.calls == [DUNE_ISBN13]

    # GET list and GET by ISBN-10 / ISBN-13
    list_response = client.get("/api/books")
    assert list_response.status_code == 200
    list_body = list_response.json()
    assert list_body["total"] == 1
    assert list_body["limit"] == 20
    assert list_body["offset"] == 0
    assert len(list_body["items"]) == 1

    get_response = client.get(f"/api/books/{DUNE_ISBN10}")
    assert get_response.status_code == 200
    assert get_response.json()["book"]["isbn"] == DUNE_ISBN13

    # PUT updates reading fields
    put_response = client.put(
        f"/api/books/{DUNE_ISBN13}",
        json={
            "status": "completed",
            "rating": 4,
            "rereads": 3,
            "notes": "Updated notes",
            "read_date": "2025-09",
        },
    )
    assert put_response.status_code == 200
    updated = put_response.json()
    assert updated["rating"] == 4
    assert updated["rereads"] == 3
    assert updated["notes"] == "Updated notes"
    assert updated["read_date"] == "2025-09"

    # DELETE removes only user_books, preserving catalog & work
    delete_response = client.delete(f"/api/books/{DUNE_ISBN10}")
    assert delete_response.status_code == 204
    assert client.get(f"/api/books/{DUNE_ISBN13}").status_code == 404
    assert repository.get_book_by_isbn(DUNE_ISBN13) is not None
    assert repository.get_work_for_isbn(DUNE_ISBN13) is not None


def test_post_book_returns_404_on_provider_miss_and_supports_manual_fallback(api_context) -> None:
    client, _, provider = api_context

    miss_response = client.post("/api/books", json={"isbn": HOBBIT_ISBN})
    assert miss_response.status_code == 404
    assert "Provide a 'title'" in miss_response.json()["detail"]
    assert provider.calls == [HOBBIT_ISBN]

    manual_response = client.post(
        "/api/books",
        json={
            "isbn": HOBBIT_ISBN,
            "title": "  The Hobbit  ",
            "authors": ["Tolkien, J. R. R."],
            "genres": ["Fantasy"],
            "publish_date": "1937",
            "language": "en-GB",
            "publisher": "George Allen & Unwin,",
            "status": "to_read",
        },
    )
    assert manual_response.status_code == 201
    book_data = manual_response.json()["book"]
    assert book_data["isbn"] == HOBBIT_ISBN
    assert book_data["title"] == "The Hobbit"
    assert book_data["authors"] == ["J. R. R. Tolkien"]
    assert book_data["language"] == "en"
    assert book_data["publisher"] == "George Allen & Unwin"


def test_books_endpoints_validate_inputs_strictly(api_context) -> None:
    client, _, provider = api_context

    # Invalid ISBNs rejected with 422 before hitting providers
    assert client.get("/api/books/1234567890").status_code == 422
    assert client.post("/api/books", json={"isbn": "1234567890"}).status_code == 422
    assert client.put("/api/books/1234567890", json={"status": "reading"}).status_code == 422
    assert client.put("/api/books/1234567890/work", json={"work_id": 1}).status_code == 422
    assert client.delete("/api/books/1234567890").status_code == 422
    assert provider.calls == []

    # Invalid tracking fields rejected with 422 (including booleans for int fields)
    assert (
        client.post("/api/books", json={"isbn": DUNE_ISBN13, "status": "finished"}).status_code
        == 422
    )
    assert client.post("/api/books", json={"isbn": DUNE_ISBN13, "rating": 11}).status_code == 422
    assert client.post("/api/books", json={"isbn": DUNE_ISBN13, "rating": -1}).status_code == 422
    assert client.post("/api/books", json={"isbn": DUNE_ISBN13, "rating": True}).status_code == 422
    assert client.post("/api/books", json={"isbn": DUNE_ISBN13, "rereads": -1}).status_code == 422
    assert (
        client.post("/api/books", json={"isbn": DUNE_ISBN13, "rereads": False}).status_code == 422
    )
    assert (
        client.post("/api/books", json={"isbn": DUNE_ISBN13, "read_date": "2024-02-30"}).status_code
        == 422
    )

    # Not-found errors on valid untracked ISBNs
    assert client.get(f"/api/books/{EXTRA_ISBN}").status_code == 404
    assert client.put(f"/api/books/{EXTRA_ISBN}", json={"status": "reading"}).status_code == 404
    assert client.delete(f"/api/books/{EXTRA_ISBN}").status_code == 404


def test_post_book_returns_502_when_external_provider_returns_mismatched_isbn() -> None:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    bad_provider = StubBookProvider(
        {DUNE_ISBN13: Book(isbn=HOBBIT_ISBN, title="Wrong Book", authors=["Someone"])}
    )
    app = create_app()
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_external_provider] = lambda: bad_provider
    app.dependency_overrides[get_current_user_id] = lambda: "local"

    try:
        with TestClient(app) as client:
            response = client.post("/api/books", json={"isbn": DUNE_ISBN13})
            assert response.status_code == 502
            assert repository.get_book_by_isbn(DUNE_ISBN13) is None
    finally:
        repository.close()


def test_works_rankings_editions_relink_and_merge_endpoints(api_context) -> None:
    client, _, _ = api_context

    # Track two editions of 1984 (EN + ES) -> auto-grouped into 1 work via Open Library external_key
    assert (
        client.post(
            "/api/books",
            json={
                "isbn": NINETEEN_EIGHTY_FOUR_EN,
                "status": "completed",
                "rating": 5,
                "rereads": 1,
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/books",
            json={
                "isbn": NINETEEN_EIGHTY_FOUR_ES,
                "status": "completed",
                "rating": 4,
                "rereads": 2,
            },
        ).status_code
        == 201
    )
    # Track two separate manual translations that do not auto-match
    assert (
        client.post(
            "/api/books",
            json={
                "isbn": HOBBIT_ISBN,
                "title": "The Name of the Wind",
                "authors": ["Patrick Rothfuss"],
                "genres": ["Fantasy"],
                "publish_date": "2007",
                "language": "en",
                "status": "completed",
                "rating": 5,
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/books",
            json={
                "isbn": EXTRA_ISBN,
                "title": "El nombre del viento",
                "authors": ["Patrick Rothfuss"],
                "genres": ["Classics"],
                "publish_date": "2009",
                "language": "es",
                "status": "to_read",
            },
        ).status_code
        == 201
    )

    works_response = client.get("/api/works")
    assert works_response.status_code == 200
    works_body = works_response.json()
    assert works_body["total"] == 3
    works = works_body["items"]
    assert len(works) == 3

    works_by_title = {work["canonical_title"]: work for work in works}
    work_1984 = works_by_title["1984"]
    work_en_wind = works_by_title["The Name of the Wind"]
    work_es_wind = works_by_title["El nombre del viento"]

    editions_1984 = client.get(f"/api/works/{work_1984['id']}/editions")
    assert editions_1984.status_code == 200
    assert [ed["language"] for ed in editions_1984.json()] == ["en", "es"]
    assert client.get("/api/works/99999/editions").status_code == 404
    assert client.get("/api/works/0/editions").status_code == 422

    # Merge Spanish Name of the Wind work into English work
    merge_response = client.post(
        "/api/works/merge",
        json={"source_work_id": work_es_wind["id"], "target_work_id": work_en_wind["id"]},
    )
    assert merge_response.status_code == 200
    assert merge_response.json()["id"] == work_en_wind["id"]
    assert merge_response.json()["genres"] == ["Classics", "Fantasy"]
    assert client.get(f"/api/works/{work_es_wind['id']}/editions").status_code == 404
    assert (
        client.post(
            "/api/works/merge",
            json={"source_work_id": 99999, "target_work_id": work_en_wind["id"]},
        ).status_code
        == 404
    )

    # Re-link an edition to another work via PUT /api/books/{isbn}/work
    relink_response = client.put(
        f"/api/books/{EXTRA_ISBN}/work",
        json={"work_id": work_1984["id"]},
    )
    assert relink_response.status_code == 200
    assert relink_response.json()["id"] == work_1984["id"]
    assert client.put(f"/api/books/{EXTRA_ISBN}/work", json={"work_id": 99999}).status_code == 404
    assert client.put(f"/api/books/{EXTRA_ISBN}/work", json={"work_id": True}).status_code == 422

    # Work rankings aggregate across editions
    rankings_response = client.get("/api/works/rankings")
    assert rankings_response.status_code == 200
    rankings_body = rankings_response.json()
    assert rankings_body["total"] == 2
    rankings = rankings_body["items"]
    assert len(rankings) == 2
    by_title = {item["work"]["canonical_title"]: item for item in rankings}
    assert by_title["1984"]["tracked_editions"] == 3
    assert by_title["1984"]["best_rating"] == 5
    assert by_title["1984"]["average_rating"] == 4.5
    assert by_title["1984"]["total_rereads"] == 3


def test_books_and_works_filtering_sorting_and_pagination_endpoints(api_context) -> None:
    client, _, _ = api_context

    for payload in (
        {
            "isbn": DUNE_ISBN13,
            "status": "completed",
            "rating": 5,
            "rereads": 2,
            "read_date": "2025-01-10",
        },
        {
            "isbn": NINETEEN_EIGHTY_FOUR_EN,
            "status": "completed",
            "rating": 4,
            "rereads": 1,
            "read_date": "2025-05-20",
        },
        {
            "isbn": NINETEEN_EIGHTY_FOUR_ES,
            "status": "reading",
            "rating": 3,
            "rereads": 0,
        },
        {
            "isbn": HOBBIT_ISBN,
            "title": "The Hobbit",
            "authors": ["J. R. R. Tolkien"],
            "genres": ["Fantasy"],
            "publish_date": "1937",
            "language": "en",
            "status": "to_read",
        },
    ):
        assert client.post("/api/books", json=payload).status_code == 201

    # Combined filters: genre alias + status + min_rating + language
    filtered = client.get(
        "/api/books",
        params={
            "genre": "sci-fi",
            "status": " Completed ",
            "min_rating": 4,
            "language": "en-US",
            "sort_by": "rating",
            "sort_dir": "desc",
        },
    )
    assert filtered.status_code == 200
    body = filtered.json()
    assert body["total"] == 2
    assert [item["book"]["title"] for item in body["items"]] == ["Dune", "1984"]

    # Unified q search matches author or title
    by_q = client.get("/api/books", params={"q": "tolkien"})
    assert by_q.status_code == 200
    assert by_q.json()["total"] == 1
    assert by_q.json()["items"][0]["book"]["title"] == "The Hobbit"

    # Sorting with NULLs last + pagination slice
    paged = client.get(
        "/api/books",
        params={"sort_by": "rating", "sort_dir": "desc", "limit": 2, "offset": 2},
    )
    assert paged.status_code == 200
    paged_body = paged.json()
    assert paged_body["total"] == 4
    assert paged_body["limit"] == 2
    assert paged_body["offset"] == 2
    assert [item["rating"] for item in paged_body["items"]] == [3, None]

    # Paginated works search and paginated rankings
    works_page = client.get("/api/works", params={"q": "orwell", "limit": 1, "offset": 0})
    assert works_page.status_code == 200
    assert works_page.json()["total"] == 1
    assert len(works_page.json()["items"]) == 1

    rankings_page = client.get("/api/works/rankings", params={"limit": 1, "offset": 1})
    assert rankings_page.status_code == 200
    assert rankings_page.json()["total"] == 3
    assert len(rankings_page.json()["items"]) == 1

    # Blank whitespace-only optional filters are treated as unset
    blank_filters = client.get(
        "/api/books",
        params={"q": "   ", "genre": "  ", "status": "   ", "language": "  "},
    )
    assert blank_filters.status_code == 200
    assert blank_filters.json()["total"] == 4

    # Strict 422 validation on query parameters
    assert client.get("/api/books", params={"limit": 0}).status_code == 422
    assert client.get("/api/books", params={"limit": 101}).status_code == 422
    assert client.get("/api/books", params={"offset": -1}).status_code == 422
    assert client.get("/api/books", params={"status": "finished"}).status_code == 422
    assert client.get("/api/books", params={"min_rating": 11}).status_code == 422
    assert client.get("/api/books", params={"min_rating": -1}).status_code == 422
    assert client.get("/api/books", params={"sort_by": "notes"}).status_code == 422
    assert client.get("/api/books", params={"sort_dir": "sideways"}).status_code == 422
    assert client.get("/api/works", params={"limit": 101}).status_code == 422
    assert client.get("/api/works/rankings", params={"offset": -1}).status_code == 422


def test_per_request_file_backed_repository_is_thread_safe(tmp_path: Path) -> None:
    db_path = tmp_path / "api_test.db"
    provider = StubBookProvider(
        {
            DUNE_ISBN13: Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                language="en",
            )
        }
    )
    app = create_app(ApiSecurityConfig(rate_limit_enabled=False))
    app.dependency_overrides[get_database_path] = lambda: db_path
    app.dependency_overrides[get_external_provider] = lambda: provider

    with TestClient(app) as client:
        created = client.post("/api/books", json={"isbn": DUNE_ISBN13, "status": "completed"})
        assert created.status_code == 201

        with ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(pool.map(lambda _: client.get("/api/books"), range(16)))

        assert all(resp.status_code == 200 for resp in responses)
        assert all(resp.json()["total"] == 1 for resp in responses)


def test_get_external_provider_degrades_gracefully_without_user_agent(monkeypatch) -> None:
    monkeypatch.setattr("src.api.dependencies.load_dotenv", lambda: False)
    monkeypatch.delenv("USER_AGENT", raising=False)
    provider_gen = get_external_provider()
    provider = next(provider_gen)
    try:
        assert provider.get_by_isbn("1234567890") is None
    finally:
        provider_gen.close()


def test_cors_allowlist_and_security_headers_are_enforced(monkeypatch) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "https://books.example.com, http://localhost:3000/")
    app = create_app()
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    app.dependency_overrides[get_repository] = lambda: repository

    try:
        with TestClient(app) as client:
            allowed = client.get("/health", headers={"Origin": "https://books.example.com"})
            assert allowed.status_code == 200
            assert allowed.headers["access-control-allow-origin"] == "https://books.example.com"
            assert allowed.headers["access-control-allow-credentials"] == "true"
            assert allowed.headers["x-content-type-options"] == "nosniff"
            assert allowed.headers["x-frame-options"] == "DENY"
            assert allowed.headers["referrer-policy"] == "no-referrer"

            for method in ("POST", "PATCH"):
                preflight = client.options(
                    "/api/books",
                    headers={
                        "Origin": "http://localhost:3000",
                        "Access-Control-Request-Method": method,
                    },
                )
                assert preflight.status_code == 200
                assert preflight.headers["access-control-allow-origin"] == "http://localhost:3000"

            disallowed = client.get("/health", headers={"Origin": "https://evil.example.com"})
            assert disallowed.status_code == 200
            assert "access-control-allow-origin" not in disallowed.headers
    finally:
        repository.close()


@pytest.mark.parametrize(
    "bad_origins",
    [
        "*",
        "http://localhost:3000,*",
        "https://*.example.com",
        "not-an-origin",
        "https://example.com/with-path",
        "https://user:pass@example.com",
    ],
)
def test_cors_rejects_wildcard_and_invalid_origins_at_startup(
    monkeypatch, bad_origins: str
) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", bad_origins)
    with pytest.raises(ConfigurationError):
        create_app()


def test_empty_cors_allowed_origins_denies_all_cross_origin_requests(monkeypatch) -> None:
    monkeypatch.setenv("CORS_ALLOWED_ORIGINS", "")
    app = create_app()
    with TestClient(app) as client:
        resp = client.get("/health", headers={"Origin": "http://localhost:3000"})
        assert resp.status_code == 200
        assert "access-control-allow-origin" not in resp.headers


@pytest.mark.parametrize(
    ("env_name", "env_value"),
    [
        ("RATE_LIMIT_ENABLED", "maybe"),
        ("RATE_LIMIT_DEFAULT", "not-a-limit"),
        ("RATE_LIMIT_WRITE", "0/invalid"),
        ("TRUST_PROXY_HEADERS", "definitely"),
        ("TRUSTED_PROXY_HOPS", "0"),
        ("TRUSTED_PROXY_HOPS", "-2"),
        ("TRUSTED_PROXY_HOPS", "abc"),
    ],
)
def test_invalid_security_env_vars_raise_configuration_error(
    monkeypatch, env_name: str, env_value: str
) -> None:
    monkeypatch.setenv(env_name, env_value)
    with pytest.raises(ConfigurationError):
        create_app()


def test_rate_limiting_enforces_separate_read_and_write_limits_and_exempts_health() -> None:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    provider = StubBookProvider(
        {
            DUNE_ISBN13: Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                language="en",
            )
        }
    )
    app = create_app(
        ApiSecurityConfig(
            rate_limit_enabled=True,
            rate_limit_default="2/minute",
            rate_limit_write="1/minute",
            trust_proxy_headers=False,
        )
    )
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_external_provider] = lambda: provider
    app.dependency_overrides[get_current_user_id] = lambda: "local"

    try:
        with TestClient(app) as client:
            # /health and OPTIONS preflight are exempt even past read/write limits
            for _ in range(5):
                assert client.get("/health").status_code == 200
                assert (
                    client.options(
                        "/api/books",
                        headers={
                            "Origin": "http://localhost:3000",
                            "Access-Control-Request-Method": "GET",
                        },
                    ).status_code
                    == 200
                )

            # Write bucket allows 1 write (POST), blocks subsequent POST/PATCH/PUT/DELETE with 429
            first_write = client.post("/api/books", json={"isbn": DUNE_ISBN13, "status": "reading"})
            assert first_write.status_code == 201
            second_write = client.post(
                "/api/books",
                json={"isbn": DUNE_ISBN13, "status": "completed"},
                headers={"Origin": "http://localhost:3000"},
            )
            assert second_write.status_code == 429
            assert "Rate limit exceeded" in second_write.json()["detail"]
            assert second_write.headers["x-content-type-options"] == "nosniff"
            assert second_write.headers["access-control-allow-origin"] == "http://localhost:3000"
            assert client.patch(f"/api/books/{DUNE_ISBN13}", json={"rating": 5}).status_code == 429
            put_resp = client.put(f"/api/books/{DUNE_ISBN13}", json={"status": "completed"})
            assert put_resp.status_code == 429
            assert client.delete(f"/api/books/{DUNE_ISBN13}").status_code == 429

            # Read bucket is independent and allows 2 GETs before 429
            first_read = client.get("/api/books")
            assert first_read.status_code == 200
            assert "x-ratelimit-limit" in first_read.headers
            assert client.get("/api/books").status_code == 200

            # Spoofing X-Forwarded-For must NOT bypass rate limits when trust_proxy_headers=False
            spoofed = client.get("/api/books", headers={"X-Forwarded-For": "203.0.113.99"})
            assert spoofed.status_code == 429
    finally:
        repository.close()


def test_rate_limiting_honors_rightmost_trusted_proxy_hop_and_blocks_left_spoofing() -> None:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    single_hop_app = create_app(
        ApiSecurityConfig(
            rate_limit_enabled=True,
            rate_limit_default="1/minute",
            trust_proxy_headers=True,
            trusted_proxy_hops=1,
        )
    )
    single_hop_app.dependency_overrides[get_repository] = lambda: repository

    two_hop_app = create_app(
        ApiSecurityConfig(
            rate_limit_enabled=True,
            rate_limit_default="1/minute",
            trust_proxy_headers=True,
            trusted_proxy_hops=2,
        )
    )
    two_hop_app.dependency_overrides[get_repository] = lambda: repository

    disabled_app = create_app(
        ApiSecurityConfig(
            rate_limit_enabled=False,
            rate_limit_default="1/minute",
        )
    )
    disabled_app.dependency_overrides[get_repository] = lambda: repository

    try:
        with TestClient(single_hop_app) as client:
            assert (
                client.get(
                    "/api/books", headers={"X-Forwarded-For": "spoof-a, 198.51.100.1"}
                ).status_code
                == 200
            )
            # Changing left-side spoofed IP still resolves to rightmost trusted hop 198.51.100.1
            assert (
                client.get(
                    "/api/books", headers={"X-Forwarded-For": "spoof-b, 198.51.100.1"}
                ).status_code
                == 429
            )
            # Distinct rightmost client IP gets its own bucket
            assert (
                client.get(
                    "/api/books",
                    headers={"X-Forwarded-For": "198.51.100.2"},
                ).status_code
                == 200
            )

        with TestClient(two_hop_app) as client:
            # With 2 trusted proxies (e.g. CDN + origin), client IP is hops[-2]
            assert (
                client.get(
                    "/api/books",
                    headers={"X-Forwarded-For": "spoof-1, 198.51.100.9, 10.0.0.5"},
                ).status_code
                == 200
            )
            assert (
                client.get(
                    "/api/books",
                    headers={"X-Forwarded-For": "spoof-2, 198.51.100.9, 10.0.0.6"},
                ).status_code
                == 429
            )

        with TestClient(disabled_app) as client:
            for _ in range(4):
                assert client.get("/api/books").status_code == 200
    finally:
        repository.close()


def test_patch_book_preserves_omitted_fields_and_clears_explicit_nulls(api_context) -> None:
    client, _, _ = api_context

    created = client.post(
        "/api/books",
        json={
            "isbn": DUNE_ISBN13,
            "status": "completed",
            "rating": 5,
            "rereads": 2,
            "notes": "Desert planet classic",
            "read_date": "2025-08-01",
        },
    )
    assert created.status_code == 201

    # Partial update modifies only rating, preserving status/rereads/notes/read_date
    patched = client.patch(f"/api/books/{DUNE_ISBN10}", json={"rating": 4})
    assert patched.status_code == 200
    body = patched.json()
    assert body["status"] == "completed"
    assert body["rating"] == 4
    assert body["rereads"] == 2
    assert body["notes"] == "Desert planet classic"
    assert body["read_date"] == "2025-08-01"

    # Explicit null clears nullable fields while preserving non-mentioned fields
    cleared = client.patch(
        f"/api/books/{DUNE_ISBN13}",
        json={"notes": None, "read_date": None, "rating": None},
    )
    assert cleared.status_code == 200
    cleared_body = cleared.json()
    assert cleared_body["status"] == "completed"
    assert cleared_body["rereads"] == 2
    assert cleared_body["rating"] is None
    assert cleared_body["notes"] is None
    assert cleared_body["read_date"] is None

    # Empty patch is a safe no-op
    noop = client.patch(f"/api/books/{DUNE_ISBN13}", json={})
    assert noop.status_code == 200
    assert noop.json() == cleared_body

    # Non-nullable fields reject explicit null
    assert client.patch(f"/api/books/{DUNE_ISBN13}", json={"status": None}).status_code == 422
    assert client.patch(f"/api/books/{DUNE_ISBN13}", json={"rereads": None}).status_code == 422
    # Missing or invalid ISBNs
    assert client.patch(f"/api/books/{HOBBIT_ISBN}", json={"rating": 5}).status_code == 404
    assert client.patch("/api/books/not-an-isbn", json={"rating": 5}).status_code == 422


def test_post_retrack_preserves_omitted_fields(api_context) -> None:
    client, _, _ = api_context

    first = client.post(
        "/api/books",
        json={
            "isbn": DUNE_ISBN13,
            "status": "completed",
            "rating": 5,
            "rereads": 2,
            "notes": "Keep me",
            "read_date": "2025-08-01",
        },
    )
    assert first.status_code == 201

    retrack = client.post(
        "/api/books",
        json={"isbn": DUNE_ISBN13, "rating": 4},
    )
    assert retrack.status_code == 200
    body = retrack.json()
    assert body["status"] == "completed"
    assert body["rating"] == 4
    assert body["rereads"] == 2
    assert body["notes"] == "Keep me"
    assert body["read_date"] == "2025-08-01"


@pytest.mark.parametrize(
    "bad_cover_url",
    [
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "ftp://example.com/cover.jpg",
        "not-a-url",
    ],
)
def test_track_book_rejects_unsafe_cover_url_and_oversized_fields(
    api_context, bad_cover_url: str
) -> None:
    client, _, _ = api_context

    resp = client.post(
        "/api/books",
        json={"isbn": HOBBIT_ISBN, "title": "The Hobbit", "cover_url": bad_cover_url},
    )
    assert resp.status_code == 422

    too_long_notes = client.post(
        "/api/books",
        json={"isbn": DUNE_ISBN13, "notes": "x" * 10_001},
    )
    assert too_long_notes.status_code == 422


def test_api_isolates_records_across_users() -> None:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    provider = StubBookProvider(
        {
            DUNE_ISBN13: Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                language="en",
            )
        }
    )
    active_user = {"id": "alice"}
    app = create_app(ApiSecurityConfig(rate_limit_enabled=False))
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_external_provider] = lambda: provider
    app.dependency_overrides[get_current_user_id] = lambda: active_user["id"]

    try:
        with TestClient(app) as client:
            assert (
                client.post(
                    "/api/books",
                    json={"isbn": DUNE_ISBN13, "status": "completed", "rating": 5},
                ).status_code
                == 201
            )

            active_user["id"] = "bob"
            assert client.get("/api/books").json()["total"] == 0
            assert client.get(f"/api/books/{DUNE_ISBN13}").status_code == 404
            assert client.patch(f"/api/books/{DUNE_ISBN13}", json={"rating": 1}).status_code == 404
            assert client.delete(f"/api/books/{DUNE_ISBN13}").status_code == 404

            active_user["id"] = "alice"
            alice_book = client.get(f"/api/books/{DUNE_ISBN13}")
            assert alice_book.status_code == 200
            assert alice_book.json()["rating"] == 5
    finally:
        repository.close()


def test_api_reads_database_url_env_var_for_persistence(monkeypatch, tmp_path: Path) -> None:
    db_file = tmp_path / "via_database_url.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    provider = StubBookProvider(
        {
            DUNE_ISBN13: Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                language="en",
            )
        }
    )
    app = create_app()
    app.dependency_overrides[get_external_provider] = lambda: provider

    with TestClient(app) as client:
        created = client.post("/api/books", json={"isbn": DUNE_ISBN13, "status": "completed"})
        assert created.status_code == 201
        listed = client.get("/api/books")
        assert listed.status_code == 200
        assert listed.json()["total"] == 1

    assert db_file.exists()


def test_api_genre_filter_unrecognized_returns_zero_and_explicit_other_matches(
    api_context,
) -> None:
    client, _repository, _provider = api_context

    # Save a manual book whose unrecognized subject normalizes to "Other"
    other_created = client.post(
        "/api/books",
        json={
            "isbn": HOBBIT_ISBN,
            "title": "Collected Poems",
            "authors": ["Some Poet"],
            "genres": ["Poetry"],
            "literary_form": "Poetry",
            "format": "Hardcover",
            "status": "completed",
        },
    )
    assert other_created.status_code == 201
    assert other_created.json()["book"]["genres"] == ["Other"]

    # Querying an unrecognized genre like "Poetry" must return 0 matches, NOT "Other"
    poetry_res = client.get("/api/books", params={"genre": "Poetry"})
    assert poetry_res.status_code == 200
    assert poetry_res.json()["total"] == 0
    assert poetry_res.json()["items"] == []

    # Querying "Other" explicitly returns the book tagged "Other"
    other_res = client.get("/api/books", params={"genre": "Other"})
    assert other_res.status_code == 200
    assert other_res.json()["total"] == 1
    assert other_res.json()["items"][0]["book"]["isbn"] == HOBBIT_ISBN


def test_api_literary_form_and_format_create_enrich_filter_and_validate(
    api_context,
) -> None:
    client, _repository, _provider = api_context

    # Provider hit enriched with caller-supplied literary_form, format, and page_count
    enriched = client.post(
        "/api/books",
        json={
            "isbn": DUNE_ISBN13,
            "literary_form": "  Novel  ",
            "format": "ebook",
            "page_count": 412,
            "status": "completed",
            "rating": 5,
        },
    )
    assert enriched.status_code == 201
    assert enriched.json()["book"]["literary_form"] == "novel"
    assert enriched.json()["book"]["format"] == "ebook"
    assert enriched.json()["book"]["page_count"] == 412

    # Manual fallback with audiobook, duration_minutes & short_stories
    manual = client.post(
        "/api/books",
        json={
            "isbn": HOBBIT_ISBN,
            "title": "Ficciones",
            "authors": ["Jorge Luis Borges"],
            "literary_form": "Short Stories",
            "format": "Audiobook",
            "duration_minutes": 345,
            "status": "reading",
        },
    )
    assert manual.status_code == 201
    assert manual.json()["book"]["literary_form"] == "short_stories"
    assert manual.json()["book"]["format"] == "audiobook"
    assert manual.json()["book"]["duration_minutes"] == 345

    # Filter by format and literary_form via query parameters
    by_format = client.get("/api/books", params={"format": "e-book"})
    assert by_format.status_code == 200
    assert by_format.json()["total"] == 1
    assert by_format.json()["items"][0]["book"]["isbn"] == DUNE_ISBN13

    by_form = client.get("/api/books", params={"literary_form": "short stories"})
    assert by_form.status_code == 200
    assert by_form.json()["total"] == 1
    assert by_form.json()["items"][0]["book"]["isbn"] == HOBBIT_ISBN

    # Invalid format, literary_form, page_count, and duration_minutes rejected with 422
    bad_post = client.post(
        "/api/books",
        json={"isbn": NINETEEN_EIGHTY_FOUR_EN, "format": "Scroll"},
    )
    assert bad_post.status_code == 422

    bad_get = client.get("/api/books", params={"format": "Scroll"})
    assert bad_get.status_code == 422

    assert (
        client.post(
            "/api/books",
            json={"isbn": NINETEEN_EIGHTY_FOUR_EN, "literary_form": "fanfic"},
        ).status_code
        == 422
    )
    assert client.get("/api/books", params={"literary_form": "fanfic"}).status_code == 422
    assert (
        client.post(
            "/api/books",
            json={"isbn": NINETEEN_EIGHTY_FOUR_EN, "page_count": 0},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/books",
            json={"isbn": NINETEEN_EIGHTY_FOUR_EN, "duration_minutes": -10},
        ).status_code
        == 422
    )


def test_api_put_validation_list_bounds_blank_title_and_valid_cover_url(api_context) -> None:
    client, _repository, _provider = api_context

    # Blank title on provider miss still returns 404 (not saved as "Unknown title")
    blank_title = client.post("/api/books", json={"isbn": HOBBIT_ISBN, "title": "   "})
    assert blank_title.status_code == 404

    # Oversized or malformed list fields and non-string notes return 422
    assert (
        client.post(
            "/api/books",
            json={"isbn": HOBBIT_ISBN, "title": "The Hobbit", "authors": ["A"] * 51},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/books",
            json={"isbn": HOBBIT_ISBN, "title": "The Hobbit", "authors": ["x" * 201]},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/books",
            json={"isbn": HOBBIT_ISBN, "title": "The Hobbit", "genres": [123]},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/books",
            json={"isbn": DUNE_ISBN13, "notes": 12345},
        ).status_code
        == 422
    )

    # Valid https:// cover_url is accepted on manual entry
    created = client.post(
        "/api/books",
        json={
            "isbn": HOBBIT_ISBN,
            "title": "The Hobbit",
            "authors": ["J. R. R. Tolkien"],
            "cover_url": "https://covers.example.com/hobbit.jpg",
            "status": "reading",
        },
    )
    assert created.status_code == 201
    assert created.json()["book"]["cover_url"] == "https://covers.example.com/hobbit.jpg"

    # PUT /api/books/{isbn} enforces strict 422 validation on every field
    assert client.put(f"/api/books/{HOBBIT_ISBN}", json={"status": "finished"}).status_code == 422
    assert client.put(f"/api/books/{HOBBIT_ISBN}", json={"rating": 11}).status_code == 422
    assert client.put(f"/api/books/{HOBBIT_ISBN}", json={"rating": -1}).status_code == 422
    assert client.put(f"/api/books/{HOBBIT_ISBN}", json={"rereads": -1}).status_code == 422
    assert (
        client.put(f"/api/books/{HOBBIT_ISBN}", json={"read_date": "2024-02-30"}).status_code == 422
    )
    assert client.put(f"/api/books/{HOBBIT_ISBN}", json={"notes": ["bad"]}).status_code == 422


def test_api_works_merge_self_merge_and_invalid_ids(api_context) -> None:
    client, _repository, _provider = api_context

    assert (
        client.post("/api/books", json={"isbn": DUNE_ISBN13, "status": "completed"}).status_code
        == 201
    )
    work_id = client.get("/api/works").json()["items"][0]["id"]

    # Self-merge is an idempotent 200
    self_merge = client.post(
        "/api/works/merge",
        json={"source_work_id": work_id, "target_work_id": work_id},
    )
    assert self_merge.status_code == 200
    assert self_merge.json()["id"] == work_id

    # Invalid work IDs return 422
    for bad_payload in (
        {"source_work_id": 0, "target_work_id": work_id},
        {"source_work_id": -1, "target_work_id": work_id},
        {"source_work_id": True, "target_work_id": work_id},
        {"source_work_id": work_id, "target_work_id": 0},
    ):
        assert client.post("/api/works/merge", json=bad_payload).status_code == 422


def test_api_title_author_filters_and_all_sort_fields(api_context) -> None:
    client, _repository, _provider = api_context

    assert (
        client.post(
            "/api/books",
            json={
                "isbn": DUNE_ISBN13,
                "status": "completed",
                "rating": 5,
                "rereads": 2,
                "read_date": "2025-01-10",
            },
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/books",
            json={
                "isbn": NINETEEN_EIGHTY_FOUR_EN,
                "status": "reading",
                "rating": 4,
                "rereads": 0,
                "read_date": "2025-06-01",
            },
        ).status_code
        == 201
    )

    by_title = client.get("/api/books", params={"title": "Dune"})
    assert by_title.status_code == 200
    assert [item["book"]["isbn"] for item in by_title.json()["items"]] == [DUNE_ISBN13]

    by_author = client.get("/api/books", params={"author": "orwell"})
    assert by_author.status_code == 200
    assert [item["book"]["isbn"] for item in by_author.json()["items"]] == [NINETEEN_EIGHTY_FOUR_EN]

    for sort_by in (
        "title",
        "author",
        "rating",
        "status",
        "read_date",
        "publish_date",
        "rereads",
        "created_at",
    ):
        for sort_dir in ("asc", "desc"):
            resp = client.get("/api/books", params={"sort_by": sort_by, "sort_dir": sort_dir})
            assert resp.status_code == 200
            assert resp.json()["total"] == 2


def test_security_config_rejects_invalid_trusted_proxy_hops_and_short_xff_chain() -> None:
    for bad_hops in (0, -1, True):
        with pytest.raises(ConfigurationError):
            ApiSecurityConfig(trusted_proxy_hops=bad_hops)  # type: ignore[arg-type]

    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    app = create_app(
        ApiSecurityConfig(
            rate_limit_enabled=True,
            rate_limit_default="1/minute",
            trust_proxy_headers=True,
            trusted_proxy_hops=3,
        )
    )
    app.dependency_overrides[get_repository] = lambda: repository

    try:
        with TestClient(app) as client:
            # When fewer hops exist than trusted_proxy_hops, falls back cleanly to hops[0]
            assert (
                client.get("/api/books", headers={"X-Forwarded-For": "198.51.100.7"}).status_code
                == 200
            )
            assert (
                client.get("/api/books", headers={"X-Forwarded-For": "198.51.100.7"}).status_code
                == 429
            )
    finally:
        repository.close()


def test_api_half_star_rating_scale_zero_through_ten(api_context) -> None:
    client, _repository, _provider = api_context

    # Track three books: 0★ (0), 4.5★ (9), and unrated (None)
    zero_resp = client.post(
        "/api/books",
        json={"isbn": DUNE_ISBN13, "status": "abandoned", "rating": 0},
    )
    assert zero_resp.status_code == 201
    assert zero_resp.json()["rating"] == 0

    half_resp = client.post(
        "/api/books",
        json={"isbn": HOBBIT_ISBN, "title": "The Hobbit", "status": "completed", "rating": 9},
    )
    assert half_resp.status_code == 201
    assert half_resp.json()["rating"] == 9

    unrated_resp = client.post(
        "/api/books",
        json={"isbn": EXTRA_ISBN, "title": "Extra Book", "status": "to_read", "rating": None},
    )
    assert unrated_resp.status_code == 201
    assert unrated_resp.json()["rating"] is None

    # min_rating=0 matches rated books including 0★, while excluding unrated (NULL)
    at_least_zero = client.get("/api/books", params={"min_rating": 0})
    assert at_least_zero.status_code == 200
    assert {item["book"]["isbn"] for item in at_least_zero.json()["items"]} == {
        DUNE_ISBN13,
        HOBBIT_ISBN,
    }

    # min_rating=9 matches only 4.5★+
    at_least_four_half = client.get("/api/books", params={"min_rating": 9})
    assert at_least_four_half.status_code == 200
    assert [item["book"]["isbn"] for item in at_least_four_half.json()["items"]] == [HOBBIT_ISBN]

    # PATCH supports setting 10 (5.0★), 0 (0★), and clearing back to None
    patched_ten = client.patch(f"/api/books/{HOBBIT_ISBN}", json={"rating": 10})
    assert patched_ten.status_code == 200
    assert patched_ten.json()["rating"] == 10

    patched_clear = client.patch(f"/api/books/{DUNE_ISBN13}", json={"rating": None})
    assert patched_clear.status_code == 200
    assert patched_clear.json()["rating"] is None


def test_api_lookup_book_local_external_errors_and_strict_rate_limit(api_context) -> None:
    client, repository, provider = api_context

    # Read-only external lookup does not persist to local catalog
    ext_resp = client.get(f"/api/books/lookup/{DUNE_ISBN10}")
    assert ext_resp.status_code == 200
    ext_body = ext_resp.json()
    assert ext_body["book"]["isbn"] == DUNE_ISBN13
    assert ext_body["book"]["title"] == "Dune"
    assert ext_body["in_local_catalog"] is False
    assert ext_body["already_tracked"] is False
    assert ext_body["existing_record"] is None
    assert repository.get_book_by_isbn(DUNE_ISBN13) is None

    # After tracking, lookup hits local catalog and returns existing_record
    created = client.post(
        "/api/books",
        json={"isbn": DUNE_ISBN13, "status": "completed", "rating": 9},
    )
    assert created.status_code == 201
    calls_before = len(provider.calls)

    local_resp = client.get(f"/api/books/lookup/{DUNE_ISBN13}")
    assert local_resp.status_code == 200
    local_body = local_resp.json()
    assert local_body["in_local_catalog"] is True
    assert local_body["already_tracked"] is True
    assert local_body["existing_record"]["id"] == created.json()["id"]
    assert local_body["existing_record"]["rating"] == 9
    assert len(provider.calls) == calls_before

    # Unknown ISBN returns 404, invalid ISBN returns 422
    assert client.get(f"/api/books/lookup/{HOBBIT_ISBN}").status_code == 404
    assert client.get("/api/books/lookup/not-an-isbn").status_code == 422

    # Strict write rate limit applies to /api/books/lookup/{isbn}
    limited_repo = SQLiteBookRepository(":memory:", check_same_thread=False)
    limited_app = create_app(
        ApiSecurityConfig(
            rate_limit_enabled=True,
            rate_limit_default="100/minute",
            rate_limit_write="1/minute",
        )
    )
    limited_app.dependency_overrides[get_repository] = lambda: limited_repo
    limited_app.dependency_overrides[get_external_provider] = lambda: provider
    try:
        with TestClient(limited_app) as limited_client:
            assert limited_client.get(f"/api/books/lookup/{DUNE_ISBN13}").status_code == 200
            assert limited_client.get(f"/api/books/lookup/{DUNE_ISBN13}").status_code == 429
    finally:
        limited_repo.close()


def test_api_isbn_less_manual_creation_and_record_id_endpoints() -> None:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    provider = StubBookProvider({})
    active_user = {"id": "alice"}
    app = create_app(ApiSecurityConfig(rate_limit_enabled=False))
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_external_provider] = lambda: provider
    app.dependency_overrides[get_current_user_id] = lambda: active_user["id"]

    try:
        with TestClient(app) as client:
            # Missing or blank title when isbn is omitted/null returns 422
            assert client.post("/api/books", json={"status": "to_read"}).status_code == 422
            assert client.post("/api/books", json={"isbn": None, "title": "   "}).status_code == 422

            # Valid ISBN-less manual creation persists source='manual' and created_by_user_id
            created = client.post(
                "/api/books",
                json={
                    "isbn": None,
                    "title": "Handcrafted Zine",
                    "authors": ["Ada Lovelace"],
                    "genres": ["Technology"],
                    "format": "other",
                    "literary_form": "essay",
                    "cover_url": "https://example.com/zine.jpg",
                    "status": "reading",
                    "rating": 8,
                    "notes": "First draft",
                },
            )
            assert created.status_code == 201
            body = created.json()
            record_id = body["id"]
            assert body["book"]["isbn"] is None
            assert body["book"]["source"] == "manual"
            assert body["book"]["created_by_user_id"] == "alice"
            assert body["book"]["cover_url"] == "https://example.com/zine.jpg"
            assert body["status"] == "reading"
            assert body["rating"] == 8

            # GET / PUT / PATCH by record ID
            fetched = client.get(f"/api/books/records/{record_id}")
            assert fetched.status_code == 200
            assert fetched.json()["id"] == record_id

            replaced = client.put(
                f"/api/books/records/{record_id}",
                json={
                    "status": "completed",
                    "rating": 9,
                    "rereads": 1,
                    "notes": "Completed zine",
                    "read_date": "2025-11-15",
                },
            )
            assert replaced.status_code == 200
            assert replaced.json()["status"] == "completed"
            assert replaced.json()["rating"] == 9
            assert replaced.json()["rereads"] == 1

            patched = client.patch(
                f"/api/books/records/{record_id}",
                json={"rating": 10, "notes": None},
            )
            assert patched.status_code == 200
            assert patched.json()["rating"] == 10
            assert patched.json()["notes"] is None
            assert patched.json()["status"] == "completed"

            # User isolation: Bob cannot read, modify, or delete Alice's record by ID
            active_user["id"] = "bob"
            assert client.get(f"/api/books/records/{record_id}").status_code == 404
            assert (
                client.put(
                    f"/api/books/records/{record_id}", json={"status": "abandoned"}
                ).status_code
                == 404
            )
            assert (
                client.patch(f"/api/books/records/{record_id}", json={"rating": 1}).status_code
                == 404
            )
            assert client.delete(f"/api/books/records/{record_id}").status_code == 404

            # Invalid record IDs return 422
            assert client.get("/api/books/records/0").status_code == 422
            assert client.delete("/api/books/records/-3").status_code == 422

            # Alice deletes her own record
            active_user["id"] = "alice"
            assert client.delete(f"/api/books/records/{record_id}").status_code == 204
            assert client.get(f"/api/books/records/{record_id}").status_code == 404
    finally:
        repository.close()


def test_api_search_q_matches_isbn_and_external_cover_fallback(api_context) -> None:
    client, _repository, _provider = api_context

    # Provider hit with existing cover_url keeps provider cover
    dune = client.post(
        "/api/books",
        json={
            "isbn": DUNE_ISBN13,
            "cover_url": "https://example.com/dune-override-ignored.jpg",
            "status": "completed",
        },
    )
    assert dune.status_code == 201
    assert dune.json()["book"]["cover_url"] == "https://example.test/dune.jpg"
    assert dune.json()["book"]["created_by_user_id"] is None

    # Provider hit without cover_url accepts caller-supplied fallback cover_url
    orwell = client.post(
        "/api/books",
        json={
            "isbn": NINETEEN_EIGHTY_FOUR_EN,
            "cover_url": "https://example.com/1984-fallback.jpg",
            "status": "reading",
        },
    )
    assert orwell.status_code == 201
    assert orwell.json()["book"]["cover_url"] == "https://example.com/1984-fallback.jpg"
    assert orwell.json()["book"]["created_by_user_id"] is None

    for query in (DUNE_ISBN13, DUNE_ISBN10, "0-441-17271-7", "9780441"):
        res = client.get("/api/books", params={"q": query})
        assert res.status_code == 200
        assert res.json()["total"] == 1
        assert res.json()["items"][0]["book"]["isbn"] == DUNE_ISBN13


def test_api_works_endpoints_isolate_private_manual_editions() -> None:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    provider = StubBookProvider(
        {
            DUNE_ISBN13: Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                genres=["Science Fiction"],
                publish_date="1965",
                work_id="/works/OL893415W",
                source="open_library",
            )
        }
    )
    active_user = {"id": "alice"}
    app = create_app(ApiSecurityConfig(rate_limit_enabled=False))
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_external_provider] = lambda: provider
    app.dependency_overrides[get_current_user_id] = lambda: active_user["id"]

    try:
        with TestClient(app) as client:
            # Bob tracks public Dune edition
            active_user["id"] = "bob"
            bob_dune = client.post(
                "/api/books",
                json={"isbn": DUNE_ISBN13, "status": "completed", "rating": 9},
            )
            assert bob_dune.status_code == 201

            # Alice creates a private manual edition sharing the Dune work AND a private-only work
            active_user["id"] = "alice"
            alice_dune_private = client.post(
                "/api/books",
                json={
                    "title": "Dune",
                    "authors": ["Frank Herbert"],
                    "format": "other",
                    "status": "reading",
                },
            )
            assert alice_dune_private.status_code == 201

            alice_secret = client.post(
                "/api/books",
                json={
                    "title": "Alice Private Manuscript",
                    "authors": ["Alice"],
                    "format": "other",
                    "status": "to_read",
                },
            )
            assert alice_secret.status_code == 201

            alice_works = client.get("/api/works")
            assert alice_works.status_code == 200
            assert alice_works.json()["total"] == 2
            dune_work_id = next(
                w["id"] for w in alice_works.json()["items"] if w["canonical_title"] == "Dune"
            )
            secret_work_id = next(
                w["id"]
                for w in alice_works.json()["items"]
                if w["canonical_title"] == "Alice Private Manuscript"
            )

            # Alice sees both editions on Dune and her private manuscript edition
            assert len(client.get(f"/api/works/{dune_work_id}/editions").json()) == 2
            assert len(client.get(f"/api/works/{secret_work_id}/editions").json()) == 1

            # Bob sees only public Dune in /api/works, only public edition on Dune,
            # 404 on Alice's private-only work, and edition_count == 1 in rankings
            active_user["id"] = "bob"
            bob_works = client.get("/api/works")
            assert bob_works.status_code == 200
            assert bob_works.json()["total"] == 1
            assert bob_works.json()["items"][0]["id"] == dune_work_id

            bob_dune_editions = client.get(f"/api/works/{dune_work_id}/editions")
            assert bob_dune_editions.status_code == 200
            assert len(bob_dune_editions.json()) == 1
            assert bob_dune_editions.json()[0]["isbn"] == DUNE_ISBN13

            assert client.get(f"/api/works/{secret_work_id}/editions").status_code == 404

            bob_rankings = client.get("/api/works/rankings")
            assert bob_rankings.status_code == 200
            assert bob_rankings.json()["total"] == 1
            assert bob_rankings.json()["items"][0]["edition_count"] == 1
    finally:
        repository.close()


def test_api_analytics_overview_advanced_year_filter_and_user_isolation() -> None:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    provider = StubBookProvider(
        {
            DUNE_ISBN13: Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                genres=["Science Fiction"],
                publish_date="1965",
                work_id="/works/OL893415W",
                literary_form="novel",
                format="paperback",
                page_count=412,
                language="en",
                source="open_library",
            )
        }
    )
    active_user = {"id": "alice"}
    app = create_app(ApiSecurityConfig(rate_limit_enabled=False))
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_external_provider] = lambda: provider
    app.dependency_overrides[get_current_user_id] = lambda: active_user["id"]

    try:
        with TestClient(app) as client:
            # Empty library returns clean zeroes
            empty_overview = client.get("/api/analytics/overview")
            assert empty_overview.status_code == 200
            assert empty_overview.json()["kpis"]["total_tracked_editions"] == 0
            assert empty_overview.json()["available_years"] == []

            empty_advanced = client.get("/api/analytics/advanced")
            assert empty_advanced.status_code == 200
            assert empty_advanced.json()["monthly_pace"] == []
            assert empty_advanced.json()["yearly_pace"] == []

            # Alice tracks public Dune paperback + a private audiobook edition of Dune + 2024 zine
            assert (
                client.post(
                    "/api/books",
                    json={
                        "isbn": DUNE_ISBN13,
                        "status": "completed",
                        "rating": 10,
                        "rereads": 2,
                        "read_date": "2025-03-14",
                    },
                ).status_code
                == 201
            )
            assert (
                client.post(
                    "/api/books",
                    json={
                        "title": "Dune",
                        "authors": ["Frank Herbert"],
                        "genres": ["Science Fiction"],
                        "literary_form": "novel",
                        "format": "audiobook",
                        "duration_minutes": 1260,
                        "language": "en",
                        "status": "completed",
                        "rating": 8,
                        "read_date": "2025",
                    },
                ).status_code
                == 201
            )
            assert (
                client.post(
                    "/api/books",
                    json={
                        "title": "Indie Essay",
                        "authors": ["Ada Lovelace"],
                        "genres": ["Technology"],
                        "literary_form": "essay",
                        "format": "ebook",
                        "page_count": 120,
                        "language": "es",
                        "status": "completed",
                        "rating": 9,
                        "read_date": "2024-11-05",
                    },
                ).status_code
                == 201
            )

            # Bob tracks nothing -> must see zero analytics (strict user isolation)
            active_user["id"] = "bob"
            bob_overview = client.get("/api/analytics/overview")
            assert bob_overview.status_code == 200
            assert bob_overview.json()["kpis"]["total_tracked_editions"] == 0
            bob_advanced = client.get("/api/analytics/advanced")
            assert bob_advanced.status_code == 200
            assert bob_advanced.json()["yearly_pace"] == []

            # Alice All-Time Overview
            active_user["id"] = "alice"
            overview = client.get("/api/analytics/overview")
            assert overview.status_code == 200
            ov = overview.json()
            assert ov["available_years"] == [2025, 2024]
            assert ov["selected_year"] is None
            assert ov["kpis"]["total_tracked_editions"] == 3
            assert ov["kpis"]["distinct_works"] == 2
            assert ov["kpis"]["completed_editions"] == 3
            assert ov["kpis"]["completed_works"] == 2
            assert ov["kpis"]["total_rereads"] == 2
            assert ov["kpis"]["total_reads_including_rereads"] == 5
            assert ov["kpis"]["total_pages_read"] == 532
            assert ov["kpis"]["total_audio_minutes"] == 1260

            # Alice 2025-filtered Advanced
            advanced = client.get("/api/analytics/advanced", params={"year": 2025, "top_n": 5})
            assert advanced.status_code == 200
            adv = advanced.json()
            assert adv["selected_year"] == 2025
            assert adv["available_years"] == [2025, 2024]
            assert len(adv["monthly_pace"]) == 12
            assert adv["monthly_pace"][2] == {
                "month": "2025-03",
                "completed_editions": 1,
                "pages_read": 412,
                "audio_minutes": 0,
            }
            assert adv["year_only_completed_count"] == 1
            assert adv["undated_completed_count"] == 0
            assert [pt["year"] for pt in adv["yearly_pace"]] == [2024, 2025]
            assert adv["reread_highlights"][0]["title"] == "Dune"
            assert adv["reread_highlights"][0]["total_rereads"] == 2

            # Invalid query parameters return 422
            assert client.get("/api/analytics/overview", params={"year": 99}).status_code == 422
            assert client.get("/api/analytics/advanced", params={"top_n": 0}).status_code == 422
            assert client.get("/api/analytics/advanced", params={"top_n": 99}).status_code == 422
    finally:
        repository.close()


def test_api_analytics_respects_read_rate_limit() -> None:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    app = create_app(
        ApiSecurityConfig(
            rate_limit_enabled=True,
            rate_limit_default="1/minute",
            rate_limit_write="5/minute",
        )
    )
    app.dependency_overrides[get_repository] = lambda: repository
    try:
        with TestClient(app) as client:
            assert client.get("/api/analytics/overview").status_code == 200
            assert client.get("/api/analytics/advanced").status_code == 429
    finally:
        repository.close()


def test_api_patch_book_edition_attributes_and_guardrails() -> None:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    active_user = {"id": "alice"}
    app = create_app(ApiSecurityConfig(rate_limit_enabled=False))
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_current_user_id] = lambda: active_user["id"]

    try:
        book_id = repository.save_book(
            Book(
                isbn="9781451673319",
                title="Fahrenheit 451",
                authors=["Ray Bradbury"],
                genres=["Science Fiction"],
                source="open_library",
            )
        )
        record_id = repository.save_user_book("alice", book_id, status="completed", rating=8)

        with TestClient(app) as client:
            resp = client.patch(
                f"/api/books/records/{record_id}/edition",
                json={
                    "format": "paperback",
                    "language": "Spanish",
                    "page_count": 176,
                    "publisher": "Debolsillo",
                    "publish_date": "2018",
                    "literary_form": "novel",
                    "genres": ["Classics", "Science Fiction"],
                    "cover_url": "https://example.com/f451-es.jpg",
                },
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["book"]["title"] == "Fahrenheit 451"
            assert body["book"]["format"] == "paperback"
            assert body["book"]["language"] == "es"
            assert body["book"]["page_count"] == 176
            assert body["book"]["publisher"] == "Debolsillo"
            assert body["book"]["publish_date"] == "2018"
            assert body["book"]["literary_form"] == "novel"
            assert body["book"]["genres"] == ["Classics", "Science Fiction"]
            assert body["book"]["cover_url"] == "https://example.com/f451-es.jpg"

            # Analytics immediately picks up the updated format, language, pages & genres
            adv = client.get("/api/analytics/advanced").json()
            assert adv["format_breakdown"][0]["format"] == "paperback"
            assert adv["format_breakdown"][0]["pages_read"] == 176
            assert adv["language_breakdown"][0]["language"] == "es"

            # Explicitly selected broad genres (Fiction, Non-Fiction, Other) persist alongside
            # specific subgenres on both the edition and its parent work
            broad_resp = client.patch(
                f"/api/books/records/{record_id}/edition",
                json={
                    "genres": [
                        "Mystery & Thriller",
                        "Science Fiction",
                        "Technology",
                        "Fiction",
                        "Non-Fiction",
                        "Other",
                    ]
                },
            )
            assert broad_resp.status_code == 200
            expected_genres = [
                "Fiction",
                "Mystery & Thriller",
                "Non-Fiction",
                "Other",
                "Science Fiction",
                "Technology",
            ]
            assert broad_resp.json()["book"]["genres"] == expected_genres
            works_resp = client.get("/api/works")
            assert works_resp.status_code == 200
            assert works_resp.json()["items"][0]["genres"] == expected_genres

            # Immutable identity fields (title, authors, isbn) are rejected with 422
            forbid_resp = client.patch(
                f"/api/books/records/{record_id}/edition",
                json={"title": "Tampered Title"},
            )
            assert forbid_resp.status_code == 422

            # Unsafe cover URL scheme is rejected with 422
            bad_cover = client.patch(
                f"/api/books/records/{record_id}/edition",
                json={"cover_url": "javascript:alert(1)"},
            )
            assert bad_cover.status_code == 422

            # Another user cannot patch Alice's tracked record
            active_user["id"] = "bob"
            forbidden = client.patch(
                f"/api/books/records/{record_id}/edition",
                json={"format": "ebook"},
            )
            assert forbidden.status_code == 404
    finally:
        repository.close()


def test_api_work_editions_tracked_only_excludes_deleted_editions() -> None:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    app = create_app(ApiSecurityConfig(rate_limit_enabled=False))
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_current_user_id] = lambda: "alice"

    try:
        ed1_id = repository.save_book(
            Book(
                isbn="9781451673319",
                title="Fahrenheit 451",
                authors=["Ray Bradbury"],
                work_id="openlibrary:/works/OL103123W",
                language="en",
                source="open_library",
            )
        )
        ed2_id = repository.save_book(
            Book(
                isbn="9788490321478",
                title="Fahrenheit 451",
                authors=["Ray Bradbury"],
                work_id="openlibrary:/works/OL103123W",
                language="es",
                source="open_library",
            )
        )
        rec1 = repository.save_user_book("alice", ed1_id, status="completed", rating=9)
        rec2 = repository.save_user_book("alice", ed2_id, status="to_read")
        work = repository.get_work_for_isbn("9781451673319")
        assert work is not None

        with TestClient(app) as client:
            assert len(client.get(f"/api/works/{work.id}/editions?tracked_only=true").json()) == 2

            # Delete one tracked edition -> tracked_only drops to 1 while catalog keeps both
            assert client.delete(f"/api/books/records/{rec2}").status_code == 204
            tracked = client.get(f"/api/works/{work.id}/editions?tracked_only=true").json()
            assert [item["isbn"] for item in tracked] == ["9781451673319"]

            all_cached = client.get(f"/api/works/{work.id}/editions").json()
            assert len(all_cached) == 2

            rankings = client.get("/api/works/rankings").json()["items"]
            assert rankings[0]["tracked_editions"] == 1
            assert rankings[0]["edition_count"] == 2

            # Delete remaining edition -> work disappears from personal rankings
            assert client.delete(f"/api/books/records/{rec1}").status_code == 204
            assert client.get("/api/works/rankings").json()["items"] == []
    finally:
        repository.close()


def test_api_reading_sessions_crud_promotion_validation_and_user_isolation() -> None:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    active_user = {"id": "alice"}
    app = create_app(ApiSecurityConfig(rate_limit_enabled=False))
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_current_user_id] = lambda: active_user["id"]

    try:
        with TestClient(app) as client:
            created = client.post(
                "/api/books",
                json={
                    "title": "Dune",
                    "authors": ["Frank Herbert"],
                    "format": "paperback",
                    "page_count": 400,
                    "status": "to_read",
                },
            )
            assert created.status_code == 201
            record_id = created.json()["id"]
            assert created.json()["progress"] is None

            # Initial sessions list is empty with zeroed progress
            empty_list = client.get(f"/api/books/records/{record_id}/sessions")
            assert empty_list.status_code == 200
            assert empty_list.json()["items"] == []
            assert empty_list.json()["progress"]["session_count"] == 0

            # Validation errors: empty session, partial date, impossible date, extra field
            assert (
                client.post(
                    f"/api/books/records/{record_id}/sessions",
                    json={"session_date": "2026-05-14"},
                ).status_code
                == 422
            )
            assert (
                client.post(
                    f"/api/books/records/{record_id}/sessions",
                    json={"session_date": "2026-05", "pages_read": 20},
                ).status_code
                == 422
            )
            assert (
                client.post(
                    f"/api/books/records/{record_id}/sessions",
                    json={"session_date": "2026-02-30", "pages_read": 20},
                ).status_code
                == 422
            )
            assert (
                client.post(
                    f"/api/books/records/{record_id}/sessions",
                    json={"session_date": "2026-05-14", "pages_read": 20, "extra_field": 1},
                ).status_code
                == 422
            )

            # Create session -> 201, promotes to_read -> reading, computes progress
            logged = client.post(
                f"/api/books/records/{record_id}/sessions",
                json={
                    "session_date": "2026-05-14",
                    "pages_read": 100,
                    "current_page": 100,
                    "duration_minutes": 75,
                    "current_chapter": "Chapter 4",
                    "notes": "Loved the Gom Jabbar scene",
                },
            )
            assert logged.status_code == 201
            payload = logged.json()
            session_id = payload["session"]["id"]
            assert payload["session"]["pages_read"] == 100
            assert payload["session"]["current_page"] == 100
            assert payload["session"]["duration_minutes"] == 75
            assert payload["session"]["current_chapter"] == "Chapter 4"
            assert payload["record"]["status"] == "reading"
            assert payload["record"]["progress"]["session_count"] == 1
            assert payload["record"]["progress"]["progress_percent"] == 25.0

            # Progress also appears in GET /api/books listing
            books_list = client.get("/api/books").json()["items"]
            assert books_list[0]["progress"]["latest_page"] == 100
            assert books_list[0]["progress"]["progress_percent"] == 25.0

            # GET sessions returns the logged session and progress
            listed = client.get(f"/api/books/records/{record_id}/sessions")
            assert listed.status_code == 200
            assert len(listed.json()["items"]) == 1
            assert listed.json()["progress"]["total_minutes_logged"] == 75

            # Another user cannot read, create, or delete Alice's sessions
            active_user["id"] = "bob"
            assert client.get(f"/api/books/records/{record_id}/sessions").status_code == 404
            assert (
                client.post(
                    f"/api/books/records/{record_id}/sessions",
                    json={"session_date": "2026-05-15", "pages_read": 10},
                ).status_code
                == 404
            )
            assert (
                client.delete(f"/api/books/records/{record_id}/sessions/{session_id}").status_code
                == 404
            )

            # Alice deletes her session -> 204, progress resets to None on record
            active_user["id"] = "alice"
            assert (
                client.delete(f"/api/books/records/{record_id}/sessions/{session_id}").status_code
                == 204
            )
            assert (
                client.delete(f"/api/books/records/{record_id}/sessions/{session_id}").status_code
                == 404
            )
            reloaded = client.get(f"/api/books/records/{record_id}")
            assert reloaded.status_code == 200
            assert reloaded.json()["progress"] is None
    finally:
        repository.close()


def test_api_session_analytics_hybrid_pace_streaks_and_active_books() -> None:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    active_user = {"id": "alice"}
    app = create_app(ApiSecurityConfig(rate_limit_enabled=False))
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_external_provider] = lambda: StubBookProvider({})
    app.dependency_overrides[get_current_user_id] = lambda: active_user["id"]

    try:
        with TestClient(app) as client:
            # 1) Completed book without sessions -> falls back to edition page_count (300)
            legacy = client.post(
                "/api/books",
                json={
                    "title": "Legacy Finished",
                    "authors": ["Author A"],
                    "status": "completed",
                    "read_date": "2025-04-10",
                    "format": "paperback",
                    "page_count": 300,
                },
            )
            assert legacy.status_code == 201

            # 2) Currently reading book with sessions logged in 2026 (no completed book in 2026 yet)
            active = client.post(
                "/api/books",
                json={
                    "title": "Active Novel",
                    "authors": ["Author B"],
                    "status": "reading",
                    "format": "paperback",
                    "page_count": 400,
                },
            )
            assert active.status_code == 201
            active_id = active.json()["id"]

            assert (
                client.post(
                    f"/api/books/records/{active_id}/sessions",
                    json={
                        "session_date": "2026-05-12",
                        "pages_read": 40,
                        "current_page": 40,
                        "duration_minutes": 35,
                        "current_chapter": "Chapter 2",
                    },
                ).status_code
                == 201
            )
            assert (
                client.post(
                    f"/api/books/records/{active_id}/sessions",
                    json={
                        "session_date": "2026-05-13",
                        "pages_read": 60,
                        "current_page": 100,
                        "duration_minutes": 50,
                        "current_chapter": "Chapter 5",
                    },
                ).status_code
                == 201
            )

            # Overview all-time includes 300 fallback + 100 session pages = 400 (no double-count)
            # and available_years includes both 2026 (from sessions) and 2025 (from read_date)
            ov_all = client.get("/api/analytics/overview")
            assert ov_all.status_code == 200
            ov_data = ov_all.json()
            assert ov_data["available_years"] == [2026, 2025]
            assert ov_data["kpis"]["total_pages_read"] == 400

            # Filtering to 2026 shows 100 session pages even though 0 books completed in 2026
            ov_2026 = client.get("/api/analytics/overview", params={"year": 2026})
            assert ov_2026.status_code == 200
            assert ov_2026.json()["kpis"]["total_pages_read"] == 100
            assert ov_2026.json()["kpis"]["completed_editions"] == 0

            # Advanced analytics exposes streaks, weekly/monthly session pace, and active_books
            adv_2026 = client.get("/api/analytics/advanced", params={"year": 2026})
            assert adv_2026.status_code == 200
            adv_data = adv_2026.json()
            assert adv_data["available_years"] == [2026, 2025]
            assert adv_data["session_activity"]["longest_streak_days"] == 2
            assert adv_data["session_activity"]["active_reading_days"] == 2
            assert adv_data["session_activity"]["total_sessions"] == 2
            assert adv_data["session_activity"]["total_pages_logged"] == 100
            assert adv_data["session_activity"]["total_minutes_logged"] == 85
            assert adv_data["session_activity"]["average_pages_per_active_day"] == 50.0
            assert len(adv_data["weekly_session_pace"]) == 1
            assert adv_data["weekly_session_pace"][0]["pages_read"] == 100
            assert len(adv_data["monthly_session_pace"]) == 12
            assert adv_data["monthly_session_pace"][4]["period"] == "2026-05"
            assert adv_data["monthly_session_pace"][4]["pages_read"] == 100
            assert len(adv_data["active_books"]) == 1
            assert adv_data["active_books"][0]["title"] == "Active Novel"
            assert adv_data["active_books"][0]["progress"]["progress_percent"] == 25.0

            # User isolation: Bob sees zero sessions / zero active books
            active_user["id"] = "bob"
            bob_adv = client.get("/api/analytics/advanced")
            assert bob_adv.status_code == 200
            assert bob_adv.json()["session_activity"]["total_sessions"] == 0
            assert bob_adv.json()["active_books"] == []
            assert bob_adv.headers.get("cache-control") == "no-store"
            assert "default-src 'none'" in (bob_adv.headers.get("content-security-policy") or "")

            # Bounds guards: 64-bit IDs, huge offset, huge rereads, invalid today -> 422
            assert client.get("/api/books", params={"offset": 10_000_000}).status_code == 422
            assert client.get("/api/books/records/999999999999999999999").status_code == 422
            assert client.get("/api/works/999999999999999999999/editions").status_code == 422
            assert (
                client.post("/api/books", json={"title": "Overflow", "rereads": 99_999}).status_code
                == 422
            )
            assert (
                client.get("/api/analytics/advanced", params={"today": "not-a-date"}).status_code
                == 422
            )
            # Valid today parameter accepted (clamped to UTC +-1 day cleanly)
            assert (
                client.get("/api/analytics/advanced", params={"today": "2026-05-15"}).status_code
                == 200
            )
    finally:
        repository.close()


def test_api_lookup_and_track_distinguish_503_provider_outage_from_404_miss() -> None:
    from src.core.errors import ProviderUnavailableError

    class OutageProvider(BookProvider):
        def get_by_isbn(self, isbn: str) -> Book | None:
            raise ProviderUnavailableError("Open Library returned HTTP 503.")

    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    app = create_app(ApiSecurityConfig(rate_limit_enabled=False))
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_external_provider] = lambda: OutageProvider()

    try:
        with TestClient(app) as client:
            lookup_resp = client.get("/api/books/lookup/9780441172719")
            assert lookup_resp.status_code == 503
            assert "Open Library returned HTTP 503." in lookup_resp.json()["detail"]

            # ISBN-only POST also informs user with 503
            track_only_isbn = client.post("/api/books", json={"isbn": "9780441172719"})
            assert track_only_isbn.status_code == 503
            assert "Open Library returned HTTP 503." in track_only_isbn.json()["detail"]

            # Manual fallback with title still succeeds even during an upstream outage!
            manual_during_outage = client.post(
                "/api/books",
                json={
                    "isbn": "9780441172719",
                    "title": "Dune (Offline Entry)",
                    "authors": ["Frank Herbert"],
                },
            )
            assert manual_during_outage.status_code == 201
            assert manual_during_outage.json()["book"]["title"] == "Dune (Offline Entry)"
    finally:
        repository.close()
