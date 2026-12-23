from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.auth import AuthConfig
from src.api.cloud import CloudConfig
from src.api.dependencies import get_database_path, get_database_url
from src.api.security import ApiSecurityConfig
from src.core.backup_restore import parse_backup_json
from src.core.errors import ShelfAlreadyExistsError
from src.core.models import Book
from src.core.validators import (
    MAX_LENT_TO_LENGTH,
    MAX_QUOTE_CHAPTER_LENGTH,
    MAX_QUOTE_NOTE_LENGTH,
    MAX_QUOTE_TEXT_LENGTH,
    MAX_SHELF_NAME_LENGTH,
    slugify_shelf_name,
    validate_book_quote_fields,
    validate_lent_date,
    validate_lent_to,
    validate_shelf_color,
    validate_shelf_name,
)
from src.infrastructure.database import _SQLITE_SCHEMA_VERSION, SQLiteBookRepository

DUNE_ISBN13 = "9780441172719"
HOBBIT_ISBN13 = "9780547928227"


def test_shelf_lending_and_quote_validators() -> None:
    assert validate_shelf_name("  Book Club  ") == "Book Club"
    assert slugify_shelf_name("Book Club 2026!") == "book-club-2026"
    assert slugify_shelf_name("Clásicos Españoles") == "clasicos-espanoles"
    # Non-Latin names preserve Unicode letters deterministically; punctuation-only rejected
    assert slugify_shelf_name("日本語の棚") == "日本語の棚"
    with pytest.raises(ValueError, match="letter or number"):
        slugify_shelf_name("!!!")

    for bad_name in ("", "   ", "a" * (MAX_SHELF_NAME_LENGTH + 1), "Bad\x00Name"):
        with pytest.raises(ValueError):
            validate_shelf_name(bad_name)

    assert validate_shelf_color(None) is None
    assert validate_shelf_color("") is None
    assert validate_shelf_color("SAGE") == "sage"
    assert validate_shelf_color("ocean") == "ocean"
    with pytest.raises(ValueError):
        validate_shelf_color("neon-pink")

    assert validate_lent_to(None) is None
    assert validate_lent_to("   ") is None
    assert validate_lent_to("  Alex Rivera  ") == "Alex Rivera"
    with pytest.raises(ValueError):
        validate_lent_to("x" * (MAX_LENT_TO_LENGTH + 1))

    assert validate_lent_date(None) is None
    assert validate_lent_date("") is None
    assert validate_lent_date("2026-04-15") == "2026-04-15"
    for bad_date in ("2026", "2026-04", "2026-02-30", "1899-01-01", "not-a-date"):
        with pytest.raises(ValueError):
            validate_lent_date(bad_date)

    assert validate_book_quote_fields(
        quote_text="  Fear is the mind-killer.  ",
        page_number=42,
        chapter="  Chapter 1  ",
        note="  Classic litany  ",
    ) == ("Fear is the mind-killer.", 42, "Chapter 1", "Classic litany")

    with pytest.raises(ValueError):
        validate_book_quote_fields(quote_text="   ")
    with pytest.raises(ValueError):
        validate_book_quote_fields(quote_text="a" * (MAX_QUOTE_TEXT_LENGTH + 1))
    with pytest.raises(ValueError):
        validate_book_quote_fields(quote_text="Valid", page_number=0)
    with pytest.raises(ValueError):
        validate_book_quote_fields(quote_text="Valid", chapter="c" * (MAX_QUOTE_CHAPTER_LENGTH + 1))
    with pytest.raises(ValueError):
        validate_book_quote_fields(quote_text="Valid", note="n" * (MAX_QUOTE_NOTE_LENGTH + 1))


def test_sqlite_shelves_lending_quotes_isolation_cascade_and_v4_migration(tmp_path: Path) -> None:
    db_path = tmp_path / "library.db"
    with SQLiteBookRepository(db_path) as repo:
        dune_id = repo.save_book(
            Book(isbn=DUNE_ISBN13, title="Dune", authors=["Frank Herbert"], source="manual")
        )
        hobbit_id = repo.save_book(
            Book(
                isbn=HOBBIT_ISBN13, title="The Hobbit", authors=["J.R.R. Tolkien"], source="manual"
            )
        )

        alice_dune = repo.save_user_book(
            "alice",
            dune_id,
            status="completed",
            lent_to="Sam",
            lent_date="2026-03-10",
        )
        alice_hobbit = repo.save_user_book("alice", hobbit_id, status="to_read")
        bob_dune = repo.save_user_book("bob", dune_id, status="reading")

        # Create shelves & duplicate slug rejection
        owned = repo.create_shelf("alice", name="Owned", color="sage")
        favorites = repo.create_shelf("alice", name="All-Time Favorites", color="amber")
        bob_shelf = repo.create_shelf("bob", name="Owned", color="ocean")
        assert owned.slug == "owned"
        assert favorites.slug == "all-time-favorites"

        with pytest.raises(ShelfAlreadyExistsError):
            repo.create_shelf("alice", name="owned")

        # Cross-user shelf assignment must fail
        with pytest.raises(ValueError, match="Unknown shelf"):
            repo.set_user_book_shelves("alice", alice_dune, [bob_shelf.id])

        # Assign shelves & verify embedded on UserBook + book_count
        updated = repo.set_user_book_shelves("alice", alice_dune, [owned.id, favorites.id])
        assert updated is not None
        assert [s.slug for s in updated.shelves] == ["all-time-favorites", "owned"]
        assert updated.lent_to == "Sam"
        assert updated.lent_date == "2026-03-10"

        shelves_list = repo.list_shelves("alice")
        assert {s.slug: s.book_count for s in shelves_list} == {
            "all-time-favorites": 1,
            "owned": 1,
        }

        # Filter queries by shelf & lent
        by_shelf, shelf_total = repo.query_user_books("alice", shelf="owned")
        assert shelf_total == 1 and by_shelf[0].id == alice_dune

        lent_books, lent_total = repo.query_user_books("alice", lent=True)
        assert lent_total == 1 and lent_books[0].id == alice_dune

        unlent_books, unlent_total = repo.query_user_books("alice", lent=False)
        assert unlent_total == 1 and unlent_books[0].id == alice_hobbit

        # Clearing lent_to auto-clears lent_date
        returned = repo.patch_user_book_by_id("alice", alice_dune, lent_to=None)
        assert returned is not None
        assert returned.lent_to is None
        assert returned.lent_date is None

        # Rename & recolor shelf
        renamed = repo.update_shelf("alice", owned.id, name="Physical Shelf", color="terracotta")
        assert renamed is not None
        assert renamed.slug == "physical-shelf"
        assert renamed.color == "terracotta"
        assert renamed.book_count == 1

        # Quotes CRUD + cross-user isolation
        quote = repo.add_book_quote(
            "alice",
            alice_dune,
            quote_text="Fear is the mind-killer.",
            page_number=19,
            chapter="Ch. 1",
            note="Memorable opening",
        )
        assert quote is not None and quote.page_number == 19
        assert repo.list_book_quotes("bob", alice_dune) is None
        assert repo.add_book_quote("bob", alice_dune, quote_text="Intrusion") is None
        assert repo.delete_book_quote("bob", alice_dune, quote.id) is False
        assert len(repo.list_book_quotes("alice", alice_dune) or []) == 1

        # GDPR export includes shelves, lending, and quotes
        repo.patch_user_book_by_id("alice", alice_dune, lent_to="Jordan", lent_date="2026-04-01")
        exported = repo.export_user_data("alice")
        assert exported is not None
        assert len(exported.shelves) == 2
        dune_export = next(item for item in exported.books if item.record.id == alice_dune)
        assert dune_export.record.lent_to == "Jordan"
        assert len(dune_export.record.shelves) == 2
        assert len(dune_export.quotes) == 1

        # Deleting a book cascades its quotes and shelf links
        assert repo.delete_user_book_by_id("alice", alice_dune) is True
        remaining_quotes = repo._connection.execute(
            "SELECT COUNT(*) FROM book_quotes WHERE user_book_id = ?", (alice_dune,)
        ).fetchone()[0]
        assert remaining_quotes == 0

        # Deleting user account cascades remaining shelves
        assert repo.delete_user_account("alice") is True
        assert repo.list_shelves("alice") == []
        # Bob's data remains untouched
        assert len(repo.list_shelves("bob")) == 1
        assert repo.get_user_book_by_id("bob", bob_dune) is not None

    # Verify v4 -> v5 migration on an existing SQLite DB adds lent_to/lent_date & new tables
    v4_path = tmp_path / "v4_upgrade.db"
    conn = sqlite3.connect(v4_path)
    conn.execute(
        "CREATE TABLE users (id TEXT PRIMARY KEY, tier TEXT NOT NULL DEFAULT 'self_hosted')"
    )
    conn.execute(
        """
        CREATE TABLE works (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            external_key TEXT UNIQUE,
            match_key TEXT NOT NULL,
            canonical_title TEXT NOT NULL,
            authors TEXT NOT NULL,
            genres TEXT NOT NULL DEFAULT '[]',
            first_publish_date TEXT,
            literary_form TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE books_catalog (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            isbn TEXT UNIQUE,
            work_id INTEGER REFERENCES works(id),
            title TEXT NOT NULL,
            authors TEXT NOT NULL,
            genres TEXT,
            publish_date TEXT,
            format TEXT,
            page_count INTEGER,
            duration_minutes INTEGER,
            language TEXT,
            publisher TEXT,
            cover_url TEXT,
            source TEXT NOT NULL DEFAULT 'manual',
            created_by_user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE user_books (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            book_id INTEGER NOT NULL REFERENCES books_catalog(id) ON DELETE RESTRICT,
            status TEXT NOT NULL DEFAULT 'to_read',
            rating INTEGER,
            rereads INTEGER NOT NULL DEFAULT 0,
            notes TEXT,
            read_date TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, book_id)
        )
        """
    )
    conn.execute("PRAGMA user_version = 4")
    conn.commit()
    conn.close()

    with SQLiteBookRepository(v4_path) as upgraded:
        ver = upgraded._connection.execute("PRAGMA user_version").fetchone()[0]
        assert ver == _SQLITE_SCHEMA_VERSION
        cols = {
            row["name"]
            for row in upgraded._connection.execute("PRAGMA table_info(user_books)").fetchall()
        }
        assert {"lent_to", "lent_date"}.issubset(cols)
        shelf = upgraded.create_shelf("migrated", name="Owned")
        assert shelf.slug == "owned"


def _build_client(
    tmp_path: Path,
    *,
    auth_config: AuthConfig | None = None,
    cloud_config: CloudConfig | None = None,
) -> tuple[TestClient, Path]:
    db_path = tmp_path / "api_11_2.db"
    app = create_app(
        ApiSecurityConfig(
            cors_allowed_origins=("http://localhost:5173",),
            rate_limit_enabled=False,
        ),
        auth_config=auth_config or AuthConfig(auth_enabled=False),
        cloud_config=cloud_config or CloudConfig(official_cloud_mode=False),
    )
    app.dependency_overrides[get_database_url] = lambda: None
    app.dependency_overrides[get_database_path] = lambda: db_path
    return TestClient(app), db_path


def test_shelves_lending_quotes_api_and_backup_restore_roundtrip(tmp_path: Path) -> None:
    client, db_path = _build_client(tmp_path)

    with SQLiteBookRepository(db_path) as repo:
        bid = repo.save_book(
            Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                format="paperback",
                page_count=412,
                source="manual",
            )
        )
        rec_id = repo.save_user_book("local", bid, status="reading")

    # Shelves CRUD
    assert client.get("/api/shelves").json() == {"items": []}
    s1 = client.post("/api/shelves", json={"name": "Owned", "color": "sage"})
    assert s1.status_code == 201
    shelf_id = s1.json()["id"]
    assert s1.json()["slug"] == "owned"

    # Duplicate shelf returns 409
    dup = client.post("/api/shelves", json={"name": "owned"})
    assert dup.status_code == 409

    # Patch shelf name/color + 404 on unknown
    patched_shelf = client.patch(f"/api/shelves/{shelf_id}", json={"color": "plum"})
    assert patched_shelf.status_code == 200
    assert patched_shelf.json()["color"] == "plum"
    assert client.patch("/api/shelves/99999", json={"name": "Missing"}).status_code == 404

    # Assign shelf to book
    assign = client.put(f"/api/books/records/{rec_id}/shelves", json={"shelf_ids": [shelf_id]})
    assert assign.status_code == 200
    assert [s["slug"] for s in assign.json()["shelves"]] == ["owned"]

    # Patch lending onto book
    lent_res = client.patch(
        f"/api/books/records/{rec_id}",
        json={"lent_to": "Alex", "lent_date": "2026-04-02"},
    )
    assert lent_res.status_code == 200
    assert lent_res.json()["lent_to"] == "Alex"
    assert lent_res.json()["lent_date"] == "2026-04-02"

    # Filter GET /api/books by ?shelf= and ?lent=
    assert client.get("/api/books?shelf=owned").json()["total"] == 1
    assert client.get("/api/books?shelf=missing").json()["total"] == 0
    assert client.get("/api/books?lent=true").json()["total"] == 1
    assert client.get("/api/books?lent=false").json()["total"] == 0

    # Quotes CRUD
    q_create = client.post(
        f"/api/books/records/{rec_id}/quotes",
        json={
            "quote_text": "The spice must flow.",
            "page_number": 88,
            "chapter": "Book 1",
            "note": "Iconic line",
        },
    )
    assert q_create.status_code == 201
    quote_id = q_create.json()["id"]
    q_list = client.get(f"/api/books/records/{rec_id}/quotes")
    assert q_list.status_code == 200
    assert len(q_list.json()["items"]) == 1

    # Export GDPR JSON containing shelves, lending, and quotes
    export_payload = client.get("/api/auth/me/export").json()
    assert len(export_payload["shelves"]) == 1
    assert export_payload["books"][0]["record"]["lent_to"] == "Alex"
    assert len(export_payload["books"][0]["quotes"]) == 1

    # Delete quote, delete shelf, and delete book to test clean JSON restore
    assert client.delete(f"/api/books/records/{rec_id}/quotes/{quote_id}").status_code == 204
    assert client.delete(f"/api/books/records/{rec_id}/quotes/{quote_id}").status_code == 404
    assert client.delete(f"/api/shelves/{shelf_id}").status_code == 204
    assert client.delete(f"/api/shelves/{shelf_id}").status_code == 404
    assert client.delete(f"/api/books/records/{rec_id}").status_code == 204

    # Preview JSON backup
    preview = client.post(
        "/api/books/import/json/preview",
        json={"json_text": json.dumps(export_payload)},
    )
    assert preview.status_code == 200
    assert preview.json()["total_shelves"] == 1
    assert preview.json()["total_quotes"] == 1

    # Restore JSON backup
    restored = client.post(
        "/api/books/import/json",
        json={"json_text": json.dumps(export_payload), "update_existing": False},
    )
    assert restored.status_code == 200
    assert restored.json()["imported_books_count"] == 1
    assert restored.json()["shelves_restored_count"] == 1
    assert restored.json()["quotes_restored_count"] == 1
    assert restored.json()["quotes_skipped_count"] == 0

    # Verify restored state
    books_after = client.get("/api/books?shelf=owned&lent=true").json()
    assert books_after["total"] == 1
    restored_rec_id = books_after["items"][0]["id"]
    assert books_after["items"][0]["lent_to"] == "Alex"
    assert len(client.get(f"/api/books/records/{restored_rec_id}/quotes").json()["items"]) == 1

    # Idempotent re-restore skips duplicate quote
    re_restore = client.post(
        "/api/books/import/json",
        json={"json_text": json.dumps(export_payload), "update_existing": False},
    )
    assert re_restore.status_code == 200
    assert re_restore.json()["quotes_restored_count"] == 0
    assert re_restore.json()["quotes_skipped_count"] == 1


def test_backup_parser_backward_compatible_without_shelves_or_quotes() -> None:
    legacy = parse_backup_json(
        json.dumps(
            {
                "schema_version": "1.0",
                "books": [
                    {
                        "record": {
                            "book": {
                                "isbn": DUNE_ISBN13,
                                "title": "Dune",
                                "authors": ["Frank Herbert"],
                            },
                            "status": "completed",
                        },
                        "sessions": [],
                    }
                ],
            }
        )
    )
    assert legacy.total_shelves == 0
    assert legacy.total_quotes == 0
    assert legacy.entries[0].lent_to is None
    assert legacy.entries[0].shelf_slugs == ()
    assert legacy.entries[0].quotes == ()


def test_shelves_and_quotes_cloud_mode_free_access_and_csrf(tmp_path: Path) -> None:
    auth_config = AuthConfig(
        auth_enabled=True,
        local_auth_enabled=True,
        allow_registration=True,
        jwt_secret="x" * 48,
        frontend_url="http://localhost:5173",
        cookie_secure=False,
    )
    cloud_config = CloudConfig(official_cloud_mode=True, free_max_books=100)
    client, _ = _build_client(tmp_path, auth_config=auth_config, cloud_config=cloud_config)

    assert client.get("/api/shelves").status_code == 401

    reg = client.post(
        "/api/auth/register",
        headers={"Origin": "http://localhost:5173"},
        json={"username": "cloudreader", "password": "strong-password-123"},
    )
    assert reg.status_code == 201
    assert reg.json()["tier"] == "free"

    # CSRF blocks untrusted Origin
    assert (
        client.post(
            "/api/shelves",
            headers={"Origin": "https://evil.example"},
            json={"name": "Owned"},
        ).status_code
        == 403
    )

    # Free tier cloud users get full shelves, lending & quotes access
    created_shelf = client.post(
        "/api/shelves",
        headers={"Origin": "http://localhost:5173"},
        json={"name": "Owned", "color": "sage"},
    )
    assert created_shelf.status_code == 201
    shelf_id = created_shelf.json()["id"]

    tracked = client.post(
        "/api/books",
        headers={"Origin": "http://localhost:5173"},
        json={"title": "Manual Cloud Book", "authors": ["Author"], "lent_to": "Chris"},
    )
    assert tracked.status_code == 201
    rec_id = tracked.json()["id"]
    assert tracked.json()["lent_to"] == "Chris"

    assigned = client.put(
        f"/api/books/records/{rec_id}/shelves",
        headers={"Origin": "http://localhost:5173"},
        json={"shelf_ids": [shelf_id]},
    )
    assert assigned.status_code == 200
    assert len(assigned.json()["shelves"]) == 1

    quote = client.post(
        f"/api/books/records/{rec_id}/quotes",
        headers={"Origin": "http://localhost:5173"},
        json={"quote_text": "Free forever for readers."},
    )
    assert quote.status_code == 201
