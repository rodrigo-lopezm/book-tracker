from __future__ import annotations

import json
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.auth import AuthConfig
from src.api.cloud import CloudConfig
from src.api.dependencies import get_database_path, get_database_url
from src.api.security import ApiSecurityConfig
from src.core.analytics import AnalyticsEntry, AnalyticsSession, compute_goal_progress
from src.core.backup_restore import parse_backup_json
from src.core.models import Book, ReadingGoal
from src.core.validators import (
    MAX_GOAL_BOOKS,
    MAX_GOAL_LISTENING_MINUTES,
    MAX_GOAL_PAGES,
    MAX_GOAL_YEAR,
    MIN_GOAL_YEAR,
    validate_goal_year,
    validate_reading_goal_fields,
    validate_target_books,
    validate_target_listening_minutes,
    validate_target_pages,
)
from src.infrastructure.database import _SQLITE_SCHEMA_VERSION, SQLiteBookRepository

TODAY_YEAR = datetime.now(UTC).date().year


def test_goal_validators_accept_valid_and_reject_invalid() -> None:
    assert validate_goal_year(MIN_GOAL_YEAR) == MIN_GOAL_YEAR
    assert validate_goal_year(2026) == 2026
    assert validate_goal_year(MAX_GOAL_YEAR) == MAX_GOAL_YEAR
    for bad_year in (MIN_GOAL_YEAR - 1, MAX_GOAL_YEAR + 1, True, False, "2026", 2026.5):
        with pytest.raises(ValueError):
            validate_goal_year(bad_year)  # type: ignore[arg-type]

    assert validate_target_books(None) is None
    assert validate_target_books(1) == 1
    assert validate_target_books(MAX_GOAL_BOOKS) == MAX_GOAL_BOOKS
    for bad in (0, -1, MAX_GOAL_BOOKS + 1, True, 12.5, "12"):
        with pytest.raises(ValueError):
            validate_target_books(bad)  # type: ignore[arg-type]

    assert validate_target_pages(None) is None
    assert validate_target_pages(1) == 1
    assert validate_target_pages(MAX_GOAL_PAGES) == MAX_GOAL_PAGES
    for bad in (0, -10, MAX_GOAL_PAGES + 1, False, "500"):
        with pytest.raises(ValueError):
            validate_target_pages(bad)  # type: ignore[arg-type]

    assert validate_target_listening_minutes(None) is None
    assert validate_target_listening_minutes(1) == 1
    assert validate_target_listening_minutes(MAX_GOAL_LISTENING_MINUTES) == (
        MAX_GOAL_LISTENING_MINUTES
    )
    for bad in (0, -5, MAX_GOAL_LISTENING_MINUTES + 1, True, "60"):
        with pytest.raises(ValueError):
            validate_target_listening_minutes(bad)  # type: ignore[arg-type]

    assert validate_reading_goal_fields(
        year=2026,
        target_books=24,
        target_pages=8000,
        target_listening_minutes=1500,
    ) == (2026, 24, 8000, 1500)


def test_compute_goal_progress_matches_analytics_and_computes_pace() -> None:
    entries = [
        # Two editions of the same work -> counts as 1 completed work
        AnalyticsEntry(
            record_id=1,
            status="completed",
            read_date="2026-02-10",
            work_id=10,
            book_format="paperback",
            page_count=400,
        ),
        AnalyticsEntry(
            record_id=2,
            status="completed",
            read_date="2026-03-01",
            work_id=10,
            book_format="hardcover",
            page_count=412,
        ),
        # Audio book with logged session -> hybrid attribution uses session, not full duration
        AnalyticsEntry(
            record_id=3,
            status="completed",
            read_date="2026-04-05",
            work_id=20,
            book_format="audiobook",
            duration_minutes=600,
        ),
        # Currently reading book with page session logged in 2026
        AnalyticsEntry(
            record_id=4,
            status="reading",
            work_id=30,
            book_format="ebook",
            page_count=300,
        ),
    ]
    sessions = [
        AnalyticsSession(
            session_id=1,
            user_book_id=3,
            session_date="2026-04-01",
            duration_minutes=300,
        ),
        AnalyticsSession(
            session_id=2,
            user_book_id=4,
            session_date="2026-06-15",
            pages_read=188,
        ),
    ]
    goal = ReadingGoal(
        user_id="u1",
        year=2026,
        target_books=4,
        target_pages=1000,
        target_listening_minutes=600,
    )

    progress = compute_goal_progress(
        entries,
        sessions,
        year=2026,
        goal=goal,
        today=date(2026, 7, 2),  # day 183 of 365 (~50.1%)
    )
    assert progress.has_goal is True
    assert progress.days_in_year == 365
    assert progress.days_elapsed == 183
    assert progress.days_remaining == 182
    assert progress.actual_books == 2  # deduplicated works: 10 and 20
    assert progress.actual_pages == 1000  # 400 + 412 + 188
    assert progress.actual_listening_minutes == 300  # session only (no double-count)

    assert progress.books is not None
    assert progress.books.percent_complete == 50.0
    assert progress.books.pace_status == "on_track"
    assert progress.books.needed_per_day is not None

    assert progress.pages is not None
    assert progress.pages.pace_status == "completed"
    assert progress.pages.bar_percent == 100.0
    assert progress.pages.remaining == 0

    assert progress.listening_minutes is not None
    assert progress.listening_minutes.percent_complete == 50.0
    assert progress.listening_minutes.pace_status == "on_track"

    # Leap year check (2024) + missed past year + upcoming future year + exceeded >100%
    past = compute_goal_progress(
        entries,
        sessions,
        year=2024,
        goal=ReadingGoal(user_id="u1", year=2024, target_books=10),
        today=date(2026, 7, 2),
    )
    assert past.days_in_year == 366
    assert past.days_elapsed == 366
    assert past.days_remaining == 0
    assert past.books is not None and past.books.pace_status == "missed"

    future = compute_goal_progress(
        [],
        [],
        year=2028,
        goal=ReadingGoal(user_id="u1", year=2028, target_books=12),
        today=date(2026, 7, 2),
    )
    assert future.days_in_year == 366
    assert future.days_elapsed == 0
    assert future.days_remaining == 366
    assert future.books is not None and future.books.pace_status == "not_started"

    # Dec 31 must never divide by zero and should report ahead/behind properly
    dec31 = compute_goal_progress(
        entries,
        sessions,
        year=2026,
        goal=ReadingGoal(user_id="u1", year=2026, target_books=1),
        today=date(2026, 12, 31),
    )
    assert dec31.days_remaining == 0
    assert dec31.books is not None
    assert dec31.books.percent_complete == 200.0
    assert dec31.books.bar_percent == 100.0
    assert dec31.books.pace_status == "completed"
    assert dec31.books.needed_per_day == 0.0

    # Jan 1 behind vs ahead check
    behind = compute_goal_progress(
        [],
        [],
        year=2026,
        goal=ReadingGoal(user_id="u1", year=2026, target_books=20),
        today=date(2026, 7, 2),
    )
    assert behind.books is not None and behind.books.pace_status == "behind"

    ahead = compute_goal_progress(
        entries,
        sessions,
        year=2026,
        goal=ReadingGoal(user_id="u1", year=2026, target_books=20),
        today=date(2026, 1, 1),
    )
    assert ahead.books is not None and ahead.books.pace_status == "ahead"


def test_sqlite_goals_crud_export_cascade_and_v3_migration(tmp_path: Path) -> None:
    db_path = tmp_path / "goals.db"
    with SQLiteBookRepository(db_path) as repo:
        # Insert a goal via upsert (auto-creates user row if missing)
        saved_2026 = repo.upsert_reading_goal(
            "alice",
            2026,
            target_books=24,
            target_pages=8000,
            target_listening_minutes=1500,
        )
        assert saved_2026 is not None
        assert saved_2026.target_books == 24
        assert saved_2026.target_pages == 8000
        assert saved_2026.target_listening_minutes == 1500

        repo.upsert_reading_goal("alice", 2025, target_books=12)
        repo.upsert_reading_goal("bob", 2026, target_books=50)

        alice_goals = repo.list_reading_goals("alice")
        assert [g.year for g in alice_goals] == [2026, 2025]
        assert repo.get_reading_goal("alice", 2026) is not None
        assert repo.get_reading_goal("bob", 2025) is None

        # Clearing all three targets deletes the goal row cleanly
        cleared = repo.upsert_reading_goal(
            "alice",
            2025,
            target_books=None,
            target_pages=None,
            target_listening_minutes=None,
        )
        assert cleared is None
        assert repo.get_reading_goal("alice", 2025) is None

        # Update existing goal
        updated = repo.upsert_reading_goal("alice", 2026, target_books=30)
        assert updated is not None
        assert updated.target_books == 30
        assert updated.target_pages is None

        # GDPR export includes goals
        exported = repo.export_user_data("alice")
        assert exported is not None
        assert len(exported.reading_goals) == 1
        assert exported.reading_goals[0].year == 2026
        assert exported.reading_goals[0].target_books == 30

        # Account deletion cascades reading_goals
        assert repo.delete_user_account("alice") is True
        assert repo.list_reading_goals("alice") == []
        assert len(repo.list_reading_goals("bob")) == 1

        # Explicit delete
        assert repo.delete_reading_goal("bob", 2026) is True
        assert repo.delete_reading_goal("bob", 2026) is False

    # Verify v3 -> v4 migration creates reading_goals on an existing on-disk DB
    v3_path = tmp_path / "v3_upgrade.db"
    conn = sqlite3.connect(v3_path)
    conn.execute(
        "CREATE TABLE users (id TEXT PRIMARY KEY, tier TEXT NOT NULL DEFAULT 'self_hosted')"
    )
    conn.execute("PRAGMA user_version = 3")
    conn.commit()
    conn.close()

    with SQLiteBookRepository(v3_path) as upgraded_repo:
        ver = upgraded_repo._connection.execute("PRAGMA user_version").fetchone()[0]
        assert ver == _SQLITE_SCHEMA_VERSION
        goal = upgraded_repo.upsert_reading_goal("migrated-user", 2026, target_books=10)
        assert goal is not None and goal.target_books == 10


def _build_client(
    tmp_path: Path,
    *,
    auth_config: AuthConfig | None = None,
    cloud_config: CloudConfig | None = None,
) -> tuple[TestClient, Path]:
    db_path = tmp_path / "api_goals.db"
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


def test_goals_api_crud_and_backup_restore_roundtrip(tmp_path: Path) -> None:
    client, db_path = _build_client(tmp_path)

    # Initially empty
    res = client.get("/api/goals")
    assert res.status_code == 200
    assert res.json() == {"items": []}

    # GET single year without goal returns 200 has_goal=False
    empty_year = client.get(f"/api/goals/{TODAY_YEAR}")
    assert empty_year.status_code == 200
    assert empty_year.json()["has_goal"] is False
    assert empty_year.json()["goal"] is None

    # Seed one completed book for TODAY_YEAR
    with SQLiteBookRepository(db_path) as repo:
        bid = repo.save_book(
            Book(
                isbn="9780441172719",
                title="Dune",
                authors=["Frank Herbert"],
                format="paperback",
                page_count=412,
                source="manual",
            )
        )
        repo.save_user_book("local", bid, status="completed", read_date=f"{TODAY_YEAR}-02-01")

    # PUT upsert
    put_res = client.put(
        f"/api/goals/{TODAY_YEAR}",
        json={"target_books": 10, "target_pages": 2000, "target_listening_minutes": 600},
    )
    assert put_res.status_code == 200
    body = put_res.json()
    assert body["has_goal"] is True
    assert body["actual_books"] == 1
    assert body["actual_pages"] == 412
    assert body["books"]["target"] == 10
    assert body["pages"]["target"] == 2000
    assert body["listening_minutes"]["target"] == 600

    # Extra field rejected
    bad_extra = client.put(f"/api/goals/{TODAY_YEAR}", json={"target_books": 10, "oops": 1})
    assert bad_extra.status_code == 422

    # Invalid bounds rejected
    assert client.put("/api/goals/1800", json={"target_books": 10}).status_code == 422
    assert client.put(f"/api/goals/{TODAY_YEAR}", json={"target_books": 0}).status_code == 422

    # Export JSON includes reading_goals
    export_res = client.get("/api/auth/me/export")
    assert export_res.status_code == 200
    export_payload = export_res.json()
    assert len(export_payload["reading_goals"]) == 1
    assert export_payload["reading_goals"][0]["year"] == TODAY_YEAR
    assert export_payload["reading_goals"][0]["target_books"] == 10

    # Delete existing goal
    del_res = client.delete(f"/api/goals/{TODAY_YEAR}")
    assert del_res.status_code == 204
    assert client.delete(f"/api/goals/{TODAY_YEAR}").status_code == 404

    # Restore preview & restore brings reading_goals back
    preview_res = client.post(
        "/api/books/import/json/preview",
        json={"json_text": json.dumps(export_payload)},
    )
    assert preview_res.status_code == 200
    assert preview_res.json()["total_goals"] == 1
    assert preview_res.json()["existing_goals_count"] == 0

    restore_res = client.post(
        "/api/books/import/json",
        json={"json_text": json.dumps(export_payload), "update_existing": False},
    )
    assert restore_res.status_code == 200
    assert restore_res.json()["goals_restored_count"] == 1
    assert restore_res.json()["goals_skipped_count"] == 0

    # Restoring again with update_existing=False skips duplicate goal
    skip_res = client.post(
        "/api/books/import/json",
        json={"json_text": json.dumps(export_payload), "update_existing": False},
    )
    assert skip_res.status_code == 200
    assert skip_res.json()["goals_restored_count"] == 0
    assert skip_res.json()["goals_skipped_count"] == 1

    # Updating target & restoring with update_existing=True overwrites goal
    export_payload["reading_goals"][0]["target_books"] = 42
    overwrite_res = client.post(
        "/api/books/import/json",
        json={"json_text": json.dumps(export_payload), "update_existing": True},
    )
    assert overwrite_res.status_code == 200
    assert overwrite_res.json()["goals_restored_count"] == 1
    assert client.get(f"/api/goals/{TODAY_YEAR}").json()["books"]["target"] == 42

    # Clearing all targets via PUT removes the goal row
    clear_res = client.put(
        f"/api/goals/{TODAY_YEAR}",
        json={"target_books": None, "target_pages": None, "target_listening_minutes": None},
    )
    assert clear_res.status_code == 200
    assert clear_res.json()["has_goal"] is False
    assert client.get("/api/goals").json() == {"items": []}


def test_goals_backup_parser_handles_legacy_and_invalid_goals() -> None:
    legacy = parse_backup_json(json.dumps({"schema_version": "1.0", "books": []}))
    assert legacy.total_goals == 0
    assert legacy.goals == ()
    assert legacy.goal_warnings == ()

    with pytest.raises(ValueError, match="reading_goals"):
        parse_backup_json(json.dumps({"schema_version": "1.0", "books": [], "reading_goals": {}}))

    mixed = parse_backup_json(
        json.dumps(
            {
                "schema_version": "1.0",
                "books": [],
                "reading_goals": [
                    "not-a-dict",
                    {"year": 2026, "target_books": None},
                    {"year": 2026, "target_books": 15},
                    {"year": 2026, "target_books": 30},
                    {"year": 1800, "target_books": 5},
                ],
            }
        )
    )
    assert mixed.total_goals == 1
    assert mixed.goals[0].target_books == 15
    assert len(mixed.goal_warnings) == 4


def test_goals_api_cloud_mode_free_access_and_csrf(tmp_path: Path) -> None:
    auth_config = AuthConfig(
        auth_enabled=True,
        local_auth_enabled=True,
        allow_registration=True,
        jwt_secret="x" * 48,
        frontend_url="http://localhost:5173",
        cookie_secure=False,
    )
    cloud_config = CloudConfig(
        official_cloud_mode=True,
        free_max_books=100,
    )
    client, _ = _build_client(tmp_path, auth_config=auth_config, cloud_config=cloud_config)

    # Unauthenticated request rejected
    assert client.get("/api/goals").status_code == 401

    # Register free cloud user
    reg = client.post(
        "/api/auth/register",
        headers={"Origin": "http://localhost:5173"},
        json={"username": "freereader", "password": "strong-password-123"},
    )
    assert reg.status_code == 201
    assert reg.json()["tier"] == "free"

    # CSRF check blocks disallowed origin on PUT
    bad_origin = client.put(
        f"/api/goals/{TODAY_YEAR}",
        headers={"Origin": "https://evil.example"},
        json={"target_books": 12},
    )
    assert bad_origin.status_code == 403

    # Goals remain 100% free in Official Cloud Mode
    ok_put = client.put(
        f"/api/goals/{TODAY_YEAR}",
        headers={"Origin": "http://localhost:5173"},
        json={"target_books": 12},
    )
    assert ok_put.status_code == 200
    assert ok_put.json()["has_goal"] is True
    assert client.get("/api/goals").status_code == 200
