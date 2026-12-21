from __future__ import annotations

import json
from collections.abc import Iterator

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
from src.core.backup_restore import MAX_BACKUP_JSON_BYTES
from src.core.interfaces import BookProvider
from src.core.models import Book
from src.infrastructure.database import SQLiteBookRepository

DUNE_ISBN13 = "9780441172719"
NINETEEN_EIGHTY_FOUR_ISBN13 = "9780451524935"
HOBBIT_ISBN13 = "9780044403371"


class _EmptyProvider(BookProvider):
    def get_by_isbn(self, isbn: str) -> Book | None:
        return None


def _make_client(
    repository: SQLiteBookRepository,
    *,
    active_user_id: dict[str, str],
    cloud_config: CloudConfig | None = None,
) -> TestClient:
    app = create_app(
        security_config=ApiSecurityConfig(rate_limit_enabled=False),
        cloud_config=CloudConfig(),
    )

    def _override_repo() -> Iterator[SQLiteBookRepository]:
        yield repository

    def _override_provider() -> Iterator[BookProvider]:
        yield _EmptyProvider()

    app.dependency_overrides[get_repository] = _override_repo
    app.dependency_overrides[get_external_provider] = _override_provider
    app.dependency_overrides[get_current_user_id] = lambda: active_user_id["id"]
    app.dependency_overrides[get_cloud_config] = lambda: cloud_config or CloudConfig()
    return TestClient(app)


def test_json_backup_round_trip_and_idempotency() -> None:
    repo = SQLiteBookRepository(":memory:", check_same_thread=False)
    active_user = {"id": "source-user"}
    client = _make_client(repo, active_user_id=active_user)

    try:
        repo.create_user_with_password(
            user_id="source-user",
            username="source_reader",
            password_hash="hashed-password",
            email="source@example.test",
            display_name="Alex Reader",
            auto_promote_first_admin=True,
        )
        repo.create_user_with_password(
            user_id="target-user",
            username="target_reader",
            password_hash="hashed-password",
            email="target@example.test",
            display_name="Jane Doe",
            auto_promote_first_admin=False,
        )

        # Book 1: ISBN book with edition override + multiple sessions.
        dune_book_id = repo.save_book(
            Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                genres=["Science Fiction"],
                publish_date="1965",
                page_count=412,
                language="en",
                publisher="Chilton",
                format="paperback",
                source="open_library",
            )
        )
        dune_record_id = repo.save_user_book(
            "source-user",
            dune_book_id,
            status="completed",
            rating=10,
            rereads=2,
            notes="Still unmatched.",
            read_date="2026-03-10",
        )
        repo.patch_book_edition_by_record_id(
            "source-user",
            dune_record_id,
            page_count=512,
            publisher="Ace Special",
            isolate_user_override=True,
        )
        repo.add_reading_session(
            "source-user",
            dune_record_id,
            session_date="2026-03-01",
            pages_read=200,
            current_page=200,
            current_chapter="Book I",
            notes="Arrakis arrives.",
        )
        repo.add_reading_session(
            "source-user",
            dune_record_id,
            session_date="2026-03-10",
            pages_read=312,
            current_page=512,
            duration_minutes=240,
            notes="Finished!",
        )

        # Book 2: ISBN-less manual book explicitly left on to_read with a session.
        manual_book_id = repo.save_book(
            Book(
                isbn=None,
                title="Notebook Draft",
                authors=["Jane Doe"],
                source="manual",
                created_by_user_id="source-user",
            )
        )
        manual_record_id = repo.save_user_book(
            "source-user",
            manual_book_id,
            status="to_read",
            rating=None,
            rereads=0,
            notes="Previewed first chapter.",
        )
        repo.add_reading_session(
            "source-user",
            manual_record_id,
            session_date="2026-04-01",
            pages_read=12,
            notes="Teaser",
        )
        # Preserve explicit to_read on source so round-trip checks the status guard.
        repo.patch_user_book_by_id("source-user", manual_record_id, status="to_read")

        # Export from source user via live GDPR export endpoint.
        export_domain = repo.export_user_data("source-user")
        assert export_domain is not None
        from src.api.schemas import UserDataExportResponse

        backup_json = UserDataExportResponse.from_domain(export_domain).model_dump_json()

        # Switch to target user and preview.
        active_user["id"] = "target-user"
        preview_resp = client.post(
            "/api/books/import/json/preview",
            json={"json_text": backup_json},
        )
        assert preview_resp.status_code == 200
        preview = preview_resp.json()
        assert preview["schema_version"] == "1.0"
        assert preview["total_books"] == 2
        assert preview["ready_to_import"] == 2
        assert preview["duplicate_count"] == 0
        assert preview["invalid_count"] == 0
        assert preview["total_sessions"] == 3
        assert preview["overrides_count"] == 1
        assert len(preview["sample_entries"]) == 2

        # Restore into target user.
        restore_resp = client.post(
            "/api/books/import/json",
            json={"json_text": backup_json, "update_existing": False},
        )
        assert restore_resp.status_code == 200
        restored = restore_resp.json()
        assert restored["imported_books_count"] == 2
        assert restored["updated_books_count"] == 0
        assert restored["skipped_duplicates_count"] == 0
        assert restored["sessions_restored_count"] == 3
        assert restored["sessions_skipped_count"] == 0
        assert restored["overrides_restored_count"] == 1

        target_books = repo.list_user_books("target-user")
        assert len(target_books) == 2
        by_title = {item.book.title: item for item in target_books}

        dune = by_title["Dune"]
        assert dune.status == "completed"
        assert dune.rating == 10
        assert dune.rereads == 2
        assert dune.notes == "Still unmatched."
        assert dune.read_date == "2026-03-10"
        assert dune.has_user_override is True
        assert dune.book.page_count == 512
        assert dune.book.publisher == "Ace Special"
        dune_sessions_res = repo.list_reading_sessions("target-user", dune.id)
        assert dune_sessions_res is not None
        assert len(dune_sessions_res[0]) == 2
        # Newest-first returned; verify older session got lower ID (restored chronologically).
        assert dune_sessions_res[0][0].session_date == "2026-03-10"
        assert dune_sessions_res[0][1].session_date == "2026-03-01"
        assert dune_sessions_res[0][1].id < dune_sessions_res[0][0].id

        draft = by_title["Notebook Draft"]
        assert draft.status == "to_read"
        draft_sessions_res = repo.list_reading_sessions("target-user", draft.id)
        assert draft_sessions_res is not None
        assert len(draft_sessions_res[0]) == 1

        # Re-importing the exact same backup must be completely idempotent.
        second_resp = client.post(
            "/api/books/import/json",
            json={"json_text": backup_json, "update_existing": False},
        )
        assert second_resp.status_code == 200
        second = second_resp.json()
        assert second["imported_books_count"] == 0
        assert second["updated_books_count"] == 0
        assert second["skipped_duplicates_count"] == 2
        assert second["sessions_restored_count"] == 0
        assert second["sessions_skipped_count"] == 3
    finally:
        repo.close()


def test_json_backup_non_destructive_merge_modes() -> None:
    repo = SQLiteBookRepository(":memory:", check_same_thread=False)
    active_user = {"id": "reader-1"}
    client = _make_client(repo, active_user_id=active_user)

    try:
        book_id = repo.save_book(
            Book(
                isbn=NINETEEN_EIGHTY_FOUR_ISBN13,
                title="1984",
                authors=["George Orwell"],
                source="manual",
            )
        )
        record_id = repo.save_user_book(
            "reader-1",
            book_id,
            status="to_read",
            rating=None,
            rereads=0,
            notes="Existing note stays.",
            read_date=None,
        )
        repo.add_reading_session(
            "reader-1",
            record_id,
            session_date="2026-01-05",
            pages_read=25,
        )
        repo.patch_user_book_by_id("reader-1", record_id, status="to_read")

        backup_payload = {
            "schema_version": "1.0",
            "books": [
                {
                    "record": {
                        "status": "completed",
                        "rating": 8,
                        "rereads": 2,
                        "notes": "Backup note should not overwrite.",
                        "read_date": "2026-01-20",
                        "has_user_override": True,
                        "book": {
                            "isbn": NINETEEN_EIGHTY_FOUR_ISBN13,
                            "title": "1984",
                            "authors": ["George Orwell"],
                            "page_count": 328,
                            "source": "manual",
                        },
                    },
                    "sessions": [
                        {"session_date": "2026-01-20", "pages_read": 100},
                        {"session_date": "2026-01-05", "pages_read": 25},
                    ],
                }
            ],
        }
        backup_text = json.dumps(backup_payload)

        # update_existing=False skips book metadata but still merges missing sessions.
        skip_resp = client.post(
            "/api/books/import/json",
            json={"json_text": backup_text, "update_existing": False},
        )
        assert skip_resp.status_code == 200
        skip_data = skip_resp.json()
        assert skip_data["skipped_duplicates_count"] == 1
        assert skip_data["updated_books_count"] == 0
        assert skip_data["sessions_restored_count"] == 1
        assert skip_data["sessions_skipped_count"] == 1

        after_skip = repo.get_user_book_by_id("reader-1", record_id)
        assert after_skip is not None
        assert after_skip.status == "to_read"
        assert after_skip.rating is None
        assert after_skip.notes == "Existing note stays."

        # update_existing=True fills missing fields, upgrades status, applies override, keeps note.
        update_resp = client.post(
            "/api/books/import/json",
            json={"json_text": backup_text, "update_existing": True},
        )
        assert update_resp.status_code == 200
        update_data = update_resp.json()
        assert update_data["updated_books_count"] == 1
        assert update_data["overrides_restored_count"] == 1
        assert update_data["sessions_restored_count"] == 0
        assert update_data["sessions_skipped_count"] == 2

        after_update = repo.get_user_book_by_id("reader-1", record_id)
        assert after_update is not None
        assert after_update.status == "completed"
        assert after_update.rating == 8
        assert after_update.rereads == 2
        assert after_update.read_date == "2026-01-20"
        assert after_update.notes == "Existing note stays."
        assert after_update.has_user_override is True
        assert after_update.book.page_count == 328
    finally:
        repo.close()


def test_json_backup_cloud_mode_isolation_and_quota_cap() -> None:
    repo = SQLiteBookRepository(":memory:", check_same_thread=False)
    active_user = {"id": "free-user"}
    cloud_config = CloudConfig(official_cloud_mode=True, free_max_books=2)
    client = _make_client(repo, active_user_id=active_user, cloud_config=cloud_config)

    try:
        repo.create_user_with_password(
            user_id="free-user",
            username="free_reader",
            password_hash="hashed-password",
            email="free@example.test",
            role="user",
            tier="free",
            auto_promote_first_admin=False,
        )
        # Seed a shared catalog book (Dune) that must stay unmutated globally.
        repo.save_book(
            Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                page_count=412,
                source="open_library",
            )
        )

        backup_payload = {
            "schema_version": "1.0",
            "books": [
                {
                    "record": {
                        "status": "completed",
                        "rating": 9,
                        "has_user_override": True,
                        "book": {
                            "isbn": DUNE_ISBN13,
                            "title": "Dune",
                            "authors": ["Frank Herbert"],
                            "page_count": 999,
                            "publisher": "Custom Edition",
                        },
                    },
                    "sessions": [],
                },
                {
                    "record": {
                        "status": "to_read",
                        "book": {
                            "isbn": HOBBIT_ISBN13,
                            "title": "The Hobbit",
                            "authors": ["J.R.R. Tolkien"],
                            "page_count": 310,
                        },
                    },
                    "sessions": [],
                },
                {
                    "record": {
                        "status": "to_read",
                        "book": {
                            "isbn": NINETEEN_EIGHTY_FOUR_ISBN13,
                            "title": "1984",
                            "authors": ["George Orwell"],
                        },
                    },
                    "sessions": [],
                },
            ],
        }
        backup_text = json.dumps(backup_payload)

        preview_resp = client.post(
            "/api/books/import/json/preview",
            json={"json_text": backup_text},
        )
        assert preview_resp.status_code == 200
        preview = preview_resp.json()
        assert preview["cloud_max_books"] == 2
        assert preview["cloud_remaining_slots"] == 2

        restore_resp = client.post(
            "/api/books/import/json",
            json={"json_text": backup_text, "update_existing": False},
        )
        assert restore_resp.status_code == 200
        restored = restore_resp.json()
        assert restored["imported_books_count"] == 2
        assert restored["skipped_quota_count"] == 1
        assert restored["overrides_restored_count"] == 1

        # Shared catalog Dune must remain unmodified globally.
        global_dune = repo.get_book_by_isbn(DUNE_ISBN13)
        assert global_dune is not None
        assert global_dune.page_count == 412
        assert global_dune.publisher is None

        # Non-admin unknown ISBN (The Hobbit) must be isolated privately without claiming ISBN.
        assert repo.get_book_by_isbn(HOBBIT_ISBN13) is None
        user_books = repo.list_user_books("free-user")
        assert len(user_books) == 2
        by_title = {item.book.title: item for item in user_books}
        assert by_title["Dune"].has_user_override is True
        assert by_title["Dune"].book.page_count == 999
        assert by_title["The Hobbit"].book.isbn is None
        assert by_title["The Hobbit"].book.created_by_user_id == "free-user"
    finally:
        repo.close()


def test_json_backup_validation_rejects_bad_payloads() -> None:
    repo = SQLiteBookRepository(":memory:", check_same_thread=False)
    active_user = {"id": "reader-1"}
    client = _make_client(repo, active_user_id=active_user)

    try:
        for endpoint in ("/api/books/import/json/preview", "/api/books/import/json"):
            bad_json = client.post(endpoint, json={"json_text": "{broken"})
            assert bad_json.status_code == 422

            bad_version = client.post(
                endpoint,
                json={"json_text": json.dumps({"schema_version": "2.0", "books": []})},
            )
            assert bad_version.status_code == 422

            empty_resp = client.post(endpoint, json={"json_text": "   "})
            assert empty_resp.status_code == 422

            oversized = client.post(
                endpoint,
                json={"json_text": "x" * (MAX_BACKUP_JSON_BYTES + 1)},
            )
            assert oversized.status_code == 422
    finally:
        repo.close()


def test_json_backup_preserves_multiple_editions_of_same_work_and_authorless_idempotency() -> None:
    repo = SQLiteBookRepository(":memory:", check_same_thread=False)
    active_user = {"id": "source-user"}
    client = _make_client(repo, active_user_id=active_user)
    dune_alt_isbn13 = "9780441013593"

    try:
        ed1_id = repo.save_book(
            Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                format="paperback",
                page_count=688,
                source="manual",
            )
        )
        ed2_id = repo.save_book(
            Book(
                isbn=dune_alt_isbn13,
                title="Dune",
                authors=["Frank Herbert"],
                format="hardcover",
                page_count=704,
                source="manual",
            )
        )
        zine_id = repo.save_book(
            Book(
                isbn=None,
                title="Authorless Zine",
                authors=[],
                source="manual",
                created_by_user_id="source-user",
            )
        )
        rec1 = repo.save_user_book("source-user", ed1_id, status="completed", rating=10)
        rec2 = repo.save_user_book("source-user", ed2_id, status="reading", rating=8)
        _ = repo.save_user_book("source-user", zine_id, status="to_read")
        repo.add_reading_session(
            "source-user", rec1, session_date="2026-01-10", pages_read=200, notes="Ed1 session"
        )
        repo.add_reading_session(
            "source-user", rec2, session_date="2026-02-10", pages_read=50, notes="Ed2 session"
        )

        export_domain = repo.export_user_data("source-user")
        assert export_domain is not None
        from src.api.schemas import UserDataExportResponse

        backup_json = UserDataExportResponse.from_domain(export_domain).model_dump_json()

        active_user["id"] = "target-user"
        preview = client.post(
            "/api/books/import/json/preview", json={"json_text": backup_json}
        ).json()
        assert preview["ready_to_import"] == 3
        assert preview["duplicate_count"] == 0

        restore1 = client.post(
            "/api/books/import/json", json={"json_text": backup_json, "update_existing": False}
        ).json()
        assert restore1["imported_books_count"] == 3
        assert restore1["sessions_restored_count"] == 2

        target_records = repo.list_user_books("target-user")
        assert len(target_records) == 3
        by_isbn = {r.book.isbn: r for r in target_records if r.book.isbn is not None}
        assert set(by_isbn) == {DUNE_ISBN13, dune_alt_isbn13}
        ed1_sessions = repo.list_reading_sessions("target-user", by_isbn[DUNE_ISBN13].id)
        ed2_sessions = repo.list_reading_sessions("target-user", by_isbn[dune_alt_isbn13].id)
        assert ed1_sessions is not None and [s.notes for s in ed1_sessions[0]] == ["Ed1 session"]
        assert ed2_sessions is not None and [s.notes for s in ed2_sessions[0]] == ["Ed2 session"]

        # Second restore must be 100% idempotent, including the authorless ISBN-less book.
        restore2 = client.post(
            "/api/books/import/json", json={"json_text": backup_json, "update_existing": False}
        ).json()
        assert restore2["imported_books_count"] == 0
        assert restore2["skipped_duplicates_count"] == 3
        assert restore2["sessions_restored_count"] == 0
        assert restore2["sessions_skipped_count"] == 2
    finally:
        repo.close()


def test_json_backup_override_only_update_and_auth_csrf_guards() -> None:
    from src.api.auth import AuthConfig, create_session_token
    from src.api.dependencies import get_auth_config

    repo = SQLiteBookRepository(":memory:", check_same_thread=False)
    try:
        alice = repo.create_user_with_password(
            user_id="alice-backup",
            username="aliceb",
            password_hash="not-used",
            auto_promote_first_admin=False,
        )
        book_id = repo.save_book(
            Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                page_count=412,
                source="open_library",
            )
        )
        repo.save_user_book(
            alice.id,
            book_id,
            status="completed",
            rating=10,
            rereads=1,
            notes="Keep",
            read_date="2026-01-01",
        )

        auth_config = AuthConfig(
            auth_enabled=True,
            local_auth_enabled=True,
            jwt_secret="test-secret-for-json-auth-at-least-32-chars!!",
            cookie_secure=False,
            frontend_url="http://localhost:5173",
        )
        app = create_app(
            security_config=ApiSecurityConfig(
                cors_allowed_origins=("http://localhost:5173",),
                rate_limit_enabled=False,
            ),
            auth_config=auth_config,
            cloud_config=CloudConfig(official_cloud_mode=False),
        )
        app.dependency_overrides[get_repository] = lambda: repo
        app.dependency_overrides[get_auth_config] = lambda: auth_config

        payload = json.dumps(
            {
                "schema_version": "1.0",
                "books": [
                    {
                        "record": {
                            "status": "completed",
                            "rating": 10,
                            "rereads": 1,
                            "notes": "Keep",
                            "read_date": "2026-01-01",
                            "has_user_override": True,
                            "book": {
                                "isbn": DUNE_ISBN13,
                                "title": "Dune",
                                "authors": ["Frank Herbert"],
                                "page_count": 688,
                            },
                        },
                        "sessions": [],
                    }
                ],
            }
        )

        token = create_session_token(
            user_id=alice.id,
            role=alice.role,
            token_version=alice.token_version,
            config=auth_config,
        )

        with TestClient(app) as client:
            valid_origin = {"Origin": "http://localhost:5173"}
            # Unauthenticated (with valid Origin) -> 401
            assert (
                client.post(
                    "/api/books/import/json/preview",
                    json={"json_text": payload},
                    headers=valid_origin,
                ).status_code
                == 401
            )
            assert (
                client.post(
                    "/api/books/import/json",
                    json={"json_text": payload},
                    headers=valid_origin,
                ).status_code
                == 401
            )

            # Authenticated with bad Origin -> 403 CSRF
            client.cookies.set(auth_config.cookie_name, token)
            assert (
                client.post(
                    "/api/books/import/json",
                    json={"json_text": payload, "update_existing": True},
                    headers={"Origin": "https://evil.example"},
                ).status_code
                == 403
            )

            # Valid Origin -> override-only update increments updated_books_count & overrides
            resp = client.post(
                "/api/books/import/json",
                json={"json_text": payload, "update_existing": True},
                headers={"Origin": "http://localhost:5173"},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["updated_books_count"] == 1
            assert data["skipped_duplicates_count"] == 0
            assert data["overrides_restored_count"] == 1
    finally:
        repo.close()
