from __future__ import annotations

from collections.abc import Iterator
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
from src.core.interfaces import BookProvider
from src.core.models import Book
from src.infrastructure.database import SQLiteBookRepository

DUNE_ISBN10 = "044-117 271-7"
DUNE_ISBN13 = "9780441172719"
NINETEEN_EIGHTY_FOUR_EN = "9780451524935"
NINETEEN_EIGHTY_FOUR_ES = "9788499890944"
HOBBIT_ISBN = "9780044403371"
EXTRA_ISBN = "9780804429573"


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
        "language": "en",
        "publisher": "Chilton Books",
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
    assert client.post("/api/books", json={"isbn": DUNE_ISBN13, "rating": 6}).status_code == 422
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
    assert client.get("/api/books", params={"min_rating": 6}).status_code == 422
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
    app = create_app()
    app.dependency_overrides[get_database_path] = lambda: db_path
    app.dependency_overrides[get_external_provider] = lambda: provider

    with TestClient(app) as client:
        created = client.post("/api/books", json={"isbn": DUNE_ISBN13, "status": "completed"})
        assert created.status_code == 201
        listed = client.get("/api/books")
        assert listed.status_code == 200
        assert listed.json()["total"] == 1
        assert len(listed.json()["items"]) == 1


def test_get_external_provider_degrades_gracefully_without_user_agent(monkeypatch) -> None:
    monkeypatch.setattr("src.api.dependencies.load_dotenv", lambda: False)
    monkeypatch.delenv("USER_AGENT", raising=False)
    provider_gen = get_external_provider()
    provider = next(provider_gen)
    try:
        assert provider.get_by_isbn("1234567890") is None
    finally:
        provider_gen.close()
