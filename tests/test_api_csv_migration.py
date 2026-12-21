from __future__ import annotations

import csv
import io
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.cloud import CloudConfig
from src.api.dependencies import (
    get_cloud_config,
    get_current_user_id,
    get_external_provider,
    get_repository,
)
from src.api.security import ApiSecurityConfig
from src.core.csv_migration import MAX_CSV_BYTES, MAX_ENRICH_BATCH
from src.core.errors import ProviderUnavailableError
from src.core.interfaces import BookProvider
from src.core.models import Book
from src.infrastructure.database import SQLiteBookRepository

DUNE_ISBN13 = "9780441172719"
NINETEEN_EIGHTY_FOUR_ISBN13 = "9780451524935"
HOBBIT_ISBN13 = "9780044403371"
EXTRA_ISBN13 = "9780804429573"


class StubBookProvider(BookProvider):
    def __init__(
        self,
        books_by_isbn: dict[str, Book] | None = None,
        *,
        fail_on_isbn: set[str] | None = None,
    ) -> None:
        self._books = dict(books_by_isbn or {})
        self._fail_on = set(fail_on_isbn or ())
        self.calls: list[str] = []

    def get_by_isbn(self, isbn: str) -> Book | None:
        self.calls.append(isbn)
        if isbn in self._fail_on:
            raise ProviderUnavailableError("Upstream catalog timed out.")
        return self._books.get(isbn)


@pytest.fixture
def csv_api_context() -> Iterator[tuple[TestClient, SQLiteBookRepository, StubBookProvider]]:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    provider = StubBookProvider(
        {
            DUNE_ISBN13: Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                genres=["Science Fiction", "Classics"],
                publish_date="1965-08-01",
                work_id="openlibrary:/works/OL893415W",
                language="en",
                publisher="Chilton Books",
                page_count=412,
                format="paperback",
                literary_form="novel",
                cover_url="https://example.test/dune-fetched.jpg",
            ),
            NINETEEN_EIGHTY_FOUR_ISBN13: Book(
                isbn=NINETEEN_EIGHTY_FOUR_ISBN13,
                title="1984",
                authors=["George Orwell"],
                genres=["Dystopian"],
                publish_date="1949",
                language="en",
                publisher="Signet Classics",
                page_count=328,
                cover_url="https://example.test/1984.jpg",
            ),
        }
    )
    app = create_app(
        security_config=ApiSecurityConfig(rate_limit_enabled=False),
        cloud_config=CloudConfig(official_cloud_mode=False),
    )
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_external_provider] = lambda: provider
    app.dependency_overrides[get_current_user_id] = lambda: "local"

    with TestClient(app) as client:
        yield client, repository, provider

    repository.close()


def _make_goodreads_csv(rows: list[list[str]]) -> str:
    header = [
        "Title",
        "Author",
        "Additional Authors",
        "ISBN",
        "ISBN13",
        "My Rating",
        "Publisher",
        "Binding",
        "Number of Pages",
        "Year Published",
        "Date Read",
        "Exclusive Shelf",
        "Bookshelves",
        "My Review",
        "Read Count",
    ]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(header)
    writer.writerows(rows)
    return buf.getvalue()


def test_export_csv_headers_formula_safety_roundtrip_and_route_order(csv_api_context) -> None:
    client, repository, _ = csv_api_context

    empty_resp = client.get("/api/books/export/csv")
    assert empty_resp.status_code == 200
    assert empty_resp.headers["content-type"].startswith("text/csv")
    assert (
        empty_resp.headers["content-disposition"] == 'attachment; filename="leafline-library.csv"'
    )
    assert empty_resp.headers["cache-control"] == "no-store"
    empty_rows = list(csv.reader(io.StringIO(empty_resp.text)))
    assert len(empty_rows) == 1
    assert "Leafline Rating 10" in empty_rows[0]

    book_id = repository.save_book(
        Book(
            isbn=DUNE_ISBN13,
            title="=SUM(A1:A2)",
            authors=["@Alex Reader"],
            genres=["Science Fiction"],
            publish_date="1965",
            format="hardcover",
            language="en",
            page_count=412,
            literary_form="novel",
            cover_url="https://example.test/dune.jpg",
            source="manual",
        )
    )
    repository.save_user_book(
        user_id="local",
        book_id=book_id,
        status="completed",
        rating=9,
        rereads=2,
        notes="+cmd|calc",
        read_date="2025-02-14",
    )

    export_resp = client.get("/api/books/export/csv")
    assert export_resp.status_code == 200
    assert export_resp.headers["cache-control"] == "no-store"
    exported_rows = list(csv.DictReader(io.StringIO(export_resp.text)))
    assert len(exported_rows) == 1
    row = exported_rows[0]
    assert row["Title"].startswith("'")
    assert row["Author"].startswith("'")
    assert row["My Review"].startswith("'")
    assert row["ISBN13"] == DUNE_ISBN13
    assert row["Leafline Rating 10"] == "9"
    assert row["Leafline Rereads"] == "2"

    # Round-trip preview recognizes the exported book as duplicate for same user.
    preview_resp = client.post("/api/books/import/csv/preview", json={"csv_text": export_resp.text})
    assert preview_resp.status_code == 200
    preview = preview_resp.json()
    assert preview["detected_format"] == "leafline"
    assert preview["total_rows"] == 1
    assert preview["duplicate_count"] == 1
    assert preview["ready_to_import"] == 0

    # Round-trip import into a separate user recreates lossless Leafline attributes.
    other_book_id = repository.save_book(
        Book(
            isbn=NINETEEN_EIGHTY_FOUR_ISBN13,
            title="1984",
            authors=["George Orwell"],
            genres=["Science Fiction", "Classics"],
            publish_date="1949",
            format="audiobook",
            duration_minutes=680,
            language="en",
            literary_form="novel",
            cover_url="https://example.test/1984.jpg",
            source="manual",
        )
    )
    repository.save_user_book(
        user_id="user-export",
        book_id=other_book_id,
        status="completed",
        rating=9,
        rereads=1,
        notes="Memorable reread",
        read_date="2024-11-01",
    )
    user_export_csv = None
    client.app.dependency_overrides[get_current_user_id] = lambda: "user-export"
    user_export_resp = client.get("/api/books/export/csv")
    assert user_export_resp.status_code == 200
    user_export_csv = user_export_resp.text

    client.app.dependency_overrides[get_current_user_id] = lambda: "user-import"
    import_resp = client.post("/api/books/import/csv", json={"csv_text": user_export_csv})
    assert import_resp.status_code == 200
    assert import_resp.json()["imported_count"] == 1
    imported_records = repository.list_user_books("user-import")
    assert len(imported_records) == 1
    rec = imported_records[0]
    assert rec.status == "completed"
    assert rec.rating == 9
    assert rec.rereads == 1
    assert rec.notes == "Memorable reread"
    assert rec.read_date == "2024-11-01"
    assert rec.book.format == "audiobook"
    assert rec.book.duration_minutes == 680
    assert rec.book.language == "en"
    assert rec.book.literary_form == "novel"
    assert rec.book.cover_url == "https://example.test/1984.jpg"


def test_export_csv_uses_strict_write_tier_rate_limit() -> None:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    app = create_app(
        security_config=ApiSecurityConfig(
            rate_limit_enabled=True,
            rate_limit_default="100/minute",
            rate_limit_write="2/minute",
        ),
        cloud_config=CloudConfig(official_cloud_mode=False),
    )
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_current_user_id] = lambda: "local"

    with TestClient(app) as client:
        assert client.get("/api/books/export/csv").status_code == 200
        assert client.get("/api/books/export/csv").status_code == 200
        limited = client.get("/api/books/export/csv")
        assert limited.status_code == 429
    repository.close()


def test_preview_csv_duplicates_caps_and_validation_errors(csv_api_context) -> None:
    client, repository, _ = csv_api_context

    existing_id = repository.save_book(
        Book(isbn=DUNE_ISBN13, title="Dune", authors=["Frank Herbert"], source="manual")
    )
    repository.save_user_book(user_id="local", book_id=existing_id, status="to_read")

    rows = [
        [
            "Dune",
            "Frank Herbert",
            "",
            "",
            f'="{DUNE_ISBN13}"',
            "5",
            "Chilton",
            "Paperback",
            "412",
            "1965",
            "2025-01-01",
            "read",
            "favorites",
            "Great",
            "1",
        ],
        [
            "No ISBN Book",
            "Jane Doe",
            "",
            "",
            '=""',
            "4",
            "",
            "",
            "",
            "2022",
            "",
            "to-read",
            "",
            "",
            "0",
        ],
        [
            "No ISBN Book",
            "Jane Doe",
            "",
            "",
            '=""',
            "4",
            "",
            "",
            "",
            "2022",
            "",
            "to-read",
            "",
            "",
            "0",
        ],
    ]
    # Add 27 extra valid rows and 27 invalid rows (missing title) to verify 25-row caps.
    for i in range(27):
        rows.append(
            [
                f"Sample Book {i}",
                "Alex Reader",
                "",
                "",
                "",
                "3",
                "",
                "",
                "",
                "2020",
                "",
                "to-read",
                "",
                "",
                "0",
            ]
        )
    for _ in range(27):
        rows.append(
            ["", "Missing Title Author", "", "", "", "", "", "", "", "", "", "read", "", "", "1"]
        )

    resp = client.post(
        "/api/books/import/csv/preview", json={"csv_text": _make_goodreads_csv(rows)}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["detected_format"] == "goodreads"
    assert data["total_rows"] == 57
    assert data["duplicate_count"] == 2
    assert data["invalid_count"] == 27
    assert data["ready_to_import"] == 28
    assert data["missing_isbn_count"] == 29
    assert data["ignored_custom_shelves_count"] >= 1
    assert len(data["sample_rows"]) == 25
    assert len(data["invalid_rows"]) == 25
    assert data["sample_rows"][0]["is_duplicate"] is True
    assert data["sample_rows"][1]["is_duplicate"] is False
    assert data["sample_rows"][2]["is_duplicate"] is True
    assert data["cloud_max_books"] is None
    assert data["cloud_remaining_slots"] is None

    # Empty CSV -> 422
    assert client.post("/api/books/import/csv/preview", json={"csv_text": "   "}).status_code == 422
    # Oversized CSV -> 422
    oversized = "Title,Author\n" + ("A" * MAX_CSV_BYTES)
    assert (
        client.post("/api/books/import/csv/preview", json={"csv_text": oversized}).status_code
        == 422
    )
    # Missing Title header -> 422
    assert (
        client.post(
            "/api/books/import/csv/preview", json={"csv_text": "Author,ISBN\nJane,123"}
        ).status_code
        == 422
    )


def test_import_csv_skip_update_intra_duplicates_and_cache_hit(csv_api_context) -> None:
    client, repository, provider = csv_api_context

    # Pre-seed a cached catalog row (no cover/genres/pages/language)
    # tracked as to_read with no rating/notes/date.
    cached_id = repository.save_book(
        Book(isbn=DUNE_ISBN13, title="Dune", authors=["Frank Herbert"], source="manual")
    )
    repository.save_user_book(
        user_id="local",
        book_id=cached_id,
        status="to_read",
        rating=None,
        rereads=0,
        notes=None,
        read_date=None,
    )

    csv_text = _make_goodreads_csv(
        [
            [
                "Dune",
                "Frank Herbert",
                "",
                "",
                f'="{DUNE_ISBN13}"',
                "4.5",
                "",
                "",
                "",
                "",
                "2025-03-10",
                "reading",
                "",
                "Epic desert saga",
                "0",
            ],
            [
                "1984",
                "George Orwell",
                "",
                "",
                f'="{NINETEEN_EIGHTY_FOUR_ISBN13}"',
                "0",
                "",
                "",
                "",
                "",
                "",
                "to-read",
                "",
                "",
                "0",
            ],
            [
                "1984",
                "George Orwell",
                "",
                "",
                f'="{NINETEEN_EIGHTY_FOUR_ISBN13}"',
                "5",
                "",
                "",
                "",
                "",
                "2025-04-01",
                "completed",
                "",
                "Classic dystopia",
                "2",
            ],
            [
                "ISBN-less Essay",
                "Alex Reader",
                "",
                "",
                "",
                "3",
                "",
                "",
                "",
                "2021",
                "",
                "read",
                "",
                "",
                "1",
            ],
        ]
    )

    # First import with update_existing=False skips Dune and the intra-CSV duplicate of 1984.
    skip_resp = client.post(
        "/api/books/import/csv",
        json={"csv_text": csv_text, "update_existing": False},
    )
    assert skip_resp.status_code == 200
    skip_data = skip_resp.json()
    assert skip_data["imported_count"] == 2
    assert skip_data["updated_count"] == 0
    assert skip_data["skipped_duplicates_count"] == 2
    assert len(skip_data["enrichable_record_ids"]) == 1  # Only 1984 (ISBN-less essay excluded)
    assert provider.calls == []  # Import itself never hits external API

    dune_after_skip = repository.get_user_book_by_isbn("local", DUNE_ISBN13)
    assert dune_after_skip is not None
    assert dune_after_skip.status == "to_read"
    assert dune_after_skip.rating is None

    # Second import with update_existing=True applies non-destructive updates to Dune and 1984.
    update_resp = client.post(
        "/api/books/import/csv",
        json={"csv_text": csv_text, "update_existing": True},
    )
    assert update_resp.status_code == 200
    update_data = update_resp.json()
    assert update_data["imported_count"] == 0
    assert update_data["updated_count"] == 2
    assert update_data["skipped_duplicates_count"] == 2

    dune_after_update = repository.get_user_book_by_isbn("local", DUNE_ISBN13)
    assert dune_after_update is not None
    assert dune_after_update.status == "reading"
    assert dune_after_update.rating == 9
    assert dune_after_update.read_date == "2025-03-10"
    assert dune_after_update.notes == "Epic desert saga"

    # Verify non-destructive rule: lower rating/downgraded status does not overwrite.
    downgrade_csv = _make_goodreads_csv(
        [
            [
                "1984",
                "George Orwell",
                "",
                "",
                f'="{NINETEEN_EIGHTY_FOUR_ISBN13}"',
                "1",
                "",
                "",
                "",
                "",
                "2020-01-01",
                "to-read",
                "",
                "Should not overwrite",
                "1",
            ]
        ]
    )
    downgrade_resp = client.post(
        "/api/books/import/csv",
        json={"csv_text": downgrade_csv, "update_existing": True},
    )
    assert downgrade_resp.status_code == 200
    assert downgrade_resp.json()["updated_count"] == 0
    assert downgrade_resp.json()["skipped_duplicates_count"] == 1
    orwell = repository.get_user_book_by_isbn("local", NINETEEN_EIGHTY_FOUR_ISBN13)
    assert orwell is not None
    assert orwell.status == "completed"
    assert orwell.rating == 10
    assert orwell.rereads == 1
    assert orwell.notes == "Classic dystopia"
    assert orwell.read_date == "2025-04-01"


def test_import_csv_cloud_mode_isolation_overrides_and_quota() -> None:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    free_user = repository.create_user_with_password(
        user_id="cloud-user",
        username="cloudreader",
        password_hash="not-used-in-override",
        email="reader@example.test",
        display_name="Alex Reader",
        role="user",
        tier="free",
        auto_promote_first_admin=False,
    )
    admin_user = repository.create_user_with_password(
        user_id="cloud-admin",
        username="cloudadmin",
        password_hash="not-used-in-override",
        email="admin@example.test",
        display_name="Admin User",
        role="admin",
        tier="pro",
        auto_promote_first_admin=False,
    )
    # Seed a shared catalog book missing page_count & cover_url.
    repository.save_book(
        Book(isbn=DUNE_ISBN13, title="Dune", authors=["Frank Herbert"], source="open_library")
    )

    cloud_cfg = CloudConfig(official_cloud_mode=True, free_max_books=2)
    provider = StubBookProvider(
        {
            DUNE_ISBN13: Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                cover_url="https://example.test/dune-cloud.jpg",
                page_count=412,
                language="en",
                genres=["Science Fiction"],
            )
        }
    )
    app = create_app(
        security_config=ApiSecurityConfig(rate_limit_enabled=False),
        cloud_config=CloudConfig(official_cloud_mode=False),
    )
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_cloud_config] = lambda: cloud_cfg
    app.dependency_overrides[get_external_provider] = lambda: provider
    app.dependency_overrides[get_current_user_id] = lambda: free_user.id

    csv_text = _make_goodreads_csv(
        [
            [
                "Dune",
                "Frank Herbert",
                "",
                "",
                f'="{DUNE_ISBN13}"',
                "5",
                "Chilton",
                "Paperback",
                "412",
                "1965",
                "2025-01-01",
                "read",
                "",
                "",
                "1",
            ],
            [
                "Private Cloud Book",
                "Jane Doe",
                "",
                "",
                f'="{HOBBIT_ISBN13}"',
                "4",
                "",
                "",
                "300",
                "1937",
                "",
                "to-read",
                "",
                "",
                "0",
            ],
            [
                "Over Quota Book",
                "Alex Reader",
                "",
                "",
                f'="{EXTRA_ISBN13}"',
                "3",
                "",
                "",
                "200",
                "2001",
                "",
                "to-read",
                "",
                "",
                "0",
            ],
        ]
    )

    with TestClient(app) as client:
        preview = client.post("/api/books/import/csv/preview", json={"csv_text": csv_text}).json()
        assert preview["cloud_max_books"] == 2
        assert preview["cloud_remaining_slots"] == 2

        imp = client.post("/api/books/import/csv", json={"csv_text": csv_text})
        assert imp.status_code == 200
        data = imp.json()
        assert data["imported_count"] == 2
        assert data["skipped_quota_count"] == 1

        # Cached ISBN got user override without mutating global catalog row.
        global_dune = repository.get_book_by_isbn(DUNE_ISBN13)
        assert global_dune is not None
        assert global_dune.page_count is None
        user_dune = repository.get_user_book_by_isbn(free_user.id, DUNE_ISBN13)
        assert user_dune is not None
        assert user_dune.has_user_override is True
        assert user_dune.book.page_count == 412

        # Unknown ISBN imported by non-admin was isolated as private manual (isbn=None).
        assert repository.get_book_by_isbn(HOBBIT_ISBN13) is None
        user_records = repository.list_user_books(free_user.id)
        private_books = [r for r in user_records if r.book.title == "Private Cloud Book"]
        assert len(private_books) == 1
        assert private_books[0].book.isbn is None
        assert private_books[0].book.created_by_user_id == free_user.id

        # Enriching in Cloud Mode writes to user_book_overrides without mutating global catalog.
        enrich_resp = client.post(
            "/api/books/import/csv/enrich",
            json={"record_ids": [user_dune.id]},
        )
        assert enrich_resp.status_code == 200
        assert enrich_resp.json()["enriched_count"] == 1
        assert repository.get_book_by_isbn(DUNE_ISBN13).cover_url is None  # type: ignore[union-attr]
        reloaded_dune = repository.get_user_book_by_id(free_user.id, user_dune.id)
        assert reloaded_dune is not None
        assert reloaded_dune.book.cover_url == "https://example.test/dune-cloud.jpg"
        assert reloaded_dune.has_user_override is True

        # Admin import CAN save unknown global ISBN rows.
        app.dependency_overrides[get_current_user_id] = lambda: admin_user.id
        admin_csv = _make_goodreads_csv(
            [
                [
                    "Admin Book",
                    "Alex Reader",
                    "",
                    "",
                    f'="{EXTRA_ISBN13}"',
                    "5",
                    "",
                    "",
                    "250",
                    "2020",
                    "",
                    "read",
                    "",
                    "",
                    "1",
                ]
            ]
        )
        admin_imp = client.post("/api/books/import/csv", json={"csv_text": admin_csv})
        assert admin_imp.status_code == 200
        assert admin_imp.json()["imported_count"] == 1
        global_extra = repository.get_book_by_isbn(EXTRA_ISBN13)
        assert global_extra is not None
        assert global_extra.created_by_user_id is None

    repository.close()


def test_enrich_csv_records_fills_missing_handles_miss_and_outage() -> None:
    repository = SQLiteBookRepository(":memory:", check_same_thread=False)
    dune_book_id = repository.save_book(
        Book(
            isbn=DUNE_ISBN13,
            title="Dune",
            authors=["Frank Herbert"],
            cover_url="https://example.test/keep-my-cover.jpg",
            page_count=999,
            source="manual",
        )
    )
    dune_rec_id = repository.save_user_book("local", dune_book_id, status="completed")

    hobbit_book_id = repository.save_book(
        Book(isbn=HOBBIT_ISBN13, title="The Hobbit", authors=["J.R.R. Tolkien"], source="manual")
    )
    hobbit_rec_id = repository.save_user_book("local", hobbit_book_id, status="to_read")

    orwell_book_id = repository.save_book(
        Book(
            isbn=NINETEEN_EIGHTY_FOUR_ISBN13,
            title="1984",
            authors=["George Orwell"],
            source="manual",
        )
    )
    orwell_rec_id = repository.save_user_book("local", orwell_book_id, status="reading")

    manual_book_id = repository.save_book(
        Book(
            isbn=None,
            title="Manual Note",
            authors=["Jane Doe"],
            source="manual",
            created_by_user_id="local",
        )
    )
    manual_rec_id = repository.save_user_book("local", manual_book_id, status="to_read")

    provider = StubBookProvider(
        {
            DUNE_ISBN13: Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                cover_url="https://example.test/should-not-overwrite.jpg",
                page_count=412,
                genres=["Science Fiction"],
                language="en",
                literary_form="novel",
            ),
        },
        fail_on_isbn={NINETEEN_EIGHTY_FOUR_ISBN13},
    )
    app = create_app(
        security_config=ApiSecurityConfig(rate_limit_enabled=False),
        cloud_config=CloudConfig(official_cloud_mode=False),
    )
    app.dependency_overrides[get_repository] = lambda: repository
    app.dependency_overrides[get_external_provider] = lambda: provider
    app.dependency_overrides[get_current_user_id] = lambda: "local"

    with TestClient(app) as client:
        # Validation checks
        assert (
            client.post("/api/books/import/csv/enrich", json={"record_ids": []}).status_code == 422
        )
        assert (
            client.post(
                "/api/books/import/csv/enrich",
                json={"record_ids": list(range(1, MAX_ENRICH_BATCH + 2))},
            ).status_code
            == 422
        )
        assert (
            client.post("/api/books/import/csv/enrich", json={"record_ids": [0]}).status_code == 422
        )
        assert (
            client.post("/api/books/import/csv/enrich", json={"record_ids": [True]}).status_code
            == 422
        )

        resp = client.post(
            "/api/books/import/csv/enrich",
            json={
                "record_ids": [
                    dune_rec_id,
                    dune_rec_id,
                    manual_rec_id,
                    hobbit_rec_id,
                    orwell_rec_id,
                ]
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["processed_count"] == 2  # Dune + Hobbit (Orwell errored before completing)
        assert data["enriched_count"] == 1
        assert data["not_found_count"] == 1
        assert data["provider_unavailable"] is True
        assert "timed out" in (data["provider_error"] or "")

        # Dune kept existing cover_url & page_count while gaining missing metadata.
        dune = repository.get_user_book_by_id("local", dune_rec_id)
        assert dune is not None
        assert dune.book.cover_url == "https://example.test/keep-my-cover.jpg"
        assert dune.book.page_count == 999
        assert dune.book.genres == ["Science Fiction"]
        assert dune.book.language == "en"
        assert dune.book.literary_form == "novel"
        # Manual ISBN-less record was skipped cleanly without calling provider.
        assert provider.calls == [DUNE_ISBN13, HOBBIT_ISBN13, NINETEEN_EIGHTY_FOUR_ISBN13]

    repository.close()
