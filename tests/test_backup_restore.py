import json

import pytest

from src.core.backup_restore import (
    MAX_BACKUP_BOOKS,
    MAX_BACKUP_JSON_BYTES,
    MAX_BACKUP_SESSIONS,
    ParsedBackupSession,
    match_existing_backup_entry,
    parse_backup_json,
    session_dedup_key,
)
from src.core.models import Book, ReadingSession, UserBook


def _sample_export_payload() -> dict[str, object]:
    return {
        "exported_at": "2026-12-21T09:00:00+00:00",
        "schema_version": "1.0",
        "profile": {
            "id": "user-1",
            "email": "reader@example.test",
            "username": "reader",
            "display_name": "Alex Reader",
            "role": "user",
            "tier": "self_hosted",
            "has_password": True,
            "oauth_accounts": [],
        },
        "books": [
            {
                "record": {
                    "id": 10,
                    "user_id": "user-1",
                    "status": "completed",
                    "rating": 9,
                    "rereads": 1,
                    "notes": "Memorable dystopian classic.",
                    "read_date": "2026-01-15",
                    "has_user_override": True,
                    "book": {
                        "isbn": "0451524934",
                        "title": "Nineteen Eighty-Four",
                        "authors": ["Orwell, George"],
                        "genres": ["Science Fiction", "Classics"],
                        "publish_date": "1949",
                        "work_id": "openlibrary:/works/OL1168083W",
                        "cover_url": "https://covers.example.test/1984.jpg",
                        "literary_form": "novel",
                        "format": "paperback",
                        "page_count": 328,
                        "duration_minutes": None,
                        "language": "en",
                        "publisher": "Signet Classic",
                        "source": "open_library",
                    },
                },
                # Exported newest-first (DESC); parser should reverse to oldest-first.
                "sessions": [
                    {
                        "id": 2,
                        "user_book_id": 10,
                        "session_date": "2026-01-15",
                        "pages_read": 100,
                        "current_page": 328,
                        "duration_minutes": 90,
                        "current_chapter": "Part 3",
                        "notes": "Finished!",
                    },
                    {
                        "id": 1,
                        "user_book_id": 10,
                        "session_date": "2026-01-10",
                        "pages_read": 120,
                        "current_page": 120,
                        "duration_minutes": 110,
                        "current_chapter": "Part 1",
                        "notes": "Great start.",
                    },
                    # Exact duplicate of id=1 should be deduped within the entry.
                    {
                        "id": 3,
                        "user_book_id": 10,
                        "session_date": "2026-01-10",
                        "pages_read": 120,
                        "current_page": 120,
                        "duration_minutes": 110,
                        "current_chapter": " Part 1 ",
                        "notes": "Great start. ",
                    },
                ],
            },
            {
                "record": {
                    "id": 11,
                    "user_id": "user-1",
                    "status": "reading",
                    "rating": None,
                    "rereads": 0,
                    "notes": None,
                    "read_date": None,
                    "has_user_override": False,
                    "book": {
                        "isbn": "not-an-isbn",
                        "title": "Local Zine",
                        "authors": ["Jane Doe"],
                        "cover_url": "javascript:alert(1)",
                        "source": "manual",
                    },
                },
                "sessions": [
                    {"session_date": "2026-02-01"},  # invalid: no detail fields
                    {"session_date": "2026-02-02", "pages_read": 15},
                ],
            },
        ],
        "edition_overrides": [],
    }


def test_parse_backup_json_valid_payload_and_chronological_sessions() -> None:
    raw = "\ufeff" + json.dumps(_sample_export_payload())
    result = parse_backup_json(raw)

    assert result.schema_version == "1.0"
    assert result.exported_at == "2026-12-21T09:00:00+00:00"
    assert result.total_books == 2
    assert result.overrides_count == 1
    assert result.invalid_entries == ()
    assert result.total_sessions == 3  # 2 deduped + 1 valid

    first = result.entries[0]
    assert first.isbn == "9780451524935"
    assert first.authors == ("George Orwell",)
    assert first.rating == 9
    assert first.rereads == 1
    assert first.has_user_override is True
    assert first.work_id == "openlibrary:/works/OL1168083W"
    assert [s.session_date for s in first.sessions] == ["2026-01-10", "2026-01-15"]

    second = result.entries[1]
    assert second.isbn is None
    assert second.cover_url is None
    assert second.has_user_override is False
    assert len(second.sessions) == 1
    assert second.sessions[0].pages_read == 15
    assert any("Invalid ISBN" in w for w in second.warnings)
    assert any("cover_url" in w for w in second.warnings)
    assert any("reading session" in w.lower() for w in second.warnings)


def test_parse_backup_json_records_invalid_entries_and_field_warnings() -> None:
    payload = {
        "schema_version": "1.0",
        "books": [
            "not-a-dict",
            {"record": "not-a-dict"},
            {"record": {"book": "not-a-dict"}},
            {"record": {"book": {"title": "   "}}},
            {"record": {"book": {"title": "A" * 501}}},
            {
                "record": {
                    "status": "invalid-status",
                    "rating": 99,
                    "rereads": -5,
                    "read_date": "not-a-date",
                    "notes": "x" * 10_005,
                    "book": {"title": "Edge Case Book", "authors": ["Anon"]},
                },
                "sessions": [],
            },
        ],
    }
    result = parse_backup_json(json.dumps(payload))
    assert result.total_books == 6
    assert len(result.invalid_entries) == 5
    assert len(result.entries) == 1

    entry = result.entries[0]
    assert entry.status == "to_read"
    assert entry.rating is None
    assert entry.rereads == 0
    assert entry.read_date is None
    assert entry.notes is not None and len(entry.notes) == 10_000
    assert any("Unknown status" in w for w in entry.warnings)
    assert any("rating" in w for w in entry.warnings)
    assert any("rereads" in w for w in entry.warnings)
    assert any("read_date" in w for w in entry.warnings)
    assert any("truncated" in w for w in entry.warnings)


def test_parse_backup_json_rejects_bad_envelopes_and_caps() -> None:
    with pytest.raises(ValueError, match="empty"):
        parse_backup_json("   \ufeff  ")

    with pytest.raises(ValueError, match="Invalid JSON"):
        parse_backup_json("{not json")

    with pytest.raises(ValueError, match="top-level object"):
        parse_backup_json("[]")

    with pytest.raises(ValueError, match="schema_version"):
        parse_backup_json(json.dumps({"schema_version": "9.9", "books": []}))

    with pytest.raises(ValueError, match="books"):
        parse_backup_json(json.dumps({"schema_version": "1.0", "books": {}}))

    with pytest.raises(ValueError, match="edition_overrides"):
        parse_backup_json(
            json.dumps({"schema_version": "1.0", "books": [], "edition_overrides": {}})
        )

    oversized = " " * (MAX_BACKUP_JSON_BYTES + 1)
    with pytest.raises(ValueError, match="MiB"):
        parse_backup_json('{"schema_version":"1.0","books":[]}' + oversized)

    too_many_books = {"schema_version": "1.0", "books": [{}] * (MAX_BACKUP_BOOKS + 1)}
    with pytest.raises(ValueError, match=f"{MAX_BACKUP_BOOKS:,}"):
        parse_backup_json(json.dumps(too_many_books))

    too_many_sessions = {
        "schema_version": "1.0",
        "books": [
            {
                "record": {"book": {"title": "Huge"}},
                "sessions": [{"session_date": "2026-01-01", "pages_read": 1}]
                * (MAX_BACKUP_SESSIONS + 1),
            }
        ],
    }
    with pytest.raises(ValueError, match=f"{MAX_BACKUP_SESSIONS:,}"):
        parse_backup_json(json.dumps(too_many_sessions))


def test_session_dedup_key_parity() -> None:
    domain_session = ReadingSession(
        id=1,
        user_book_id=42,
        session_date="2026-05-01",
        pages_read=30,
        current_page=60,
        duration_minutes=45,
        current_chapter=" Ch. 2 ",
        notes=" Good pace ",
    )
    backup_session = ParsedBackupSession(
        session_date="2026-05-01",
        pages_read=30,
        current_page=60,
        duration_minutes=45,
        current_chapter="Ch. 2",
        notes="Good pace",
    )
    assert session_dedup_key(domain_session) == session_dedup_key(backup_session)


def test_match_existing_backup_entry_prefers_isbn_then_match_key() -> None:
    result = parse_backup_json(json.dumps(_sample_export_payload()))
    isbn_entry = result.entries[0]
    manual_entry = result.entries[1]

    by_isbn_record = UserBook(
        id=1,
        user_id="u1",
        book=Book(isbn="9780451524935", title="1984", authors=["George Orwell"]),
        status="completed",
    )
    by_key_record = UserBook(
        id=2,
        user_id="u1",
        book=Book(isbn=None, title="Local Zine", authors=["Jane Doe"]),
        status="reading",
    )

    assert (
        match_existing_backup_entry(
            isbn_entry,
            {"9780451524935": by_isbn_record},
            {isbn_entry.match_key: by_key_record},
        )
        is by_isbn_record
    )
    assert (
        match_existing_backup_entry(
            manual_entry,
            {"9780451524935": by_isbn_record},
            {manual_entry.match_key: by_key_record},
        )
        is by_key_record
    )
    assert match_existing_backup_entry(manual_entry, {}, {}) is None


def test_backup_multi_edition_matching_authorless_caps_null_bytes_and_strict_override_flag() -> (
    None
):
    from src.core.backup_restore import MAX_WORK_ID_LENGTH
    from src.core.csv_migration import (
        MAX_AUTHOR_NAME_LENGTH,
        MAX_AUTHORS_COUNT,
        MAX_PUBLISHER_LENGTH,
        build_existing_lookup,
    )

    dune_ed1 = UserBook(
        id=1,
        user_id="u1",
        book=Book(isbn="9780441172719", title="Dune", authors=["Frank Herbert"]),
        status="completed",
    )
    authorless_manual = UserBook(
        id=2,
        user_id="u1",
        book=Book(isbn=None, title="Untitled Zine", authors=[]),
        status="to_read",
    )
    cloud_isbnless = UserBook(
        id=3,
        user_id="u1",
        book=Book(isbn=None, title="The Hobbit", authors=["J.R.R. Tolkien"]),
        status="reading",
    )
    by_isbn, by_match_key = build_existing_lookup([dune_ed1, authorless_manual, cloud_isbnless])

    payload = {
        "schema_version": "1.0",
        "books": [
            # Distinct ISBN edition of Dune must NOT collide with dune_ed1
            {
                "record": {
                    "status": "completed",
                    "has_user_override": "false",
                    "book": {
                        "isbn": "9780441013593",
                        "title": "Dune\x00",
                        "authors": [f"Frank Herbert\x00 {'x' * 300}"]
                        + [f"Coauthor {i}" for i in range(MAX_AUTHORS_COUNT + 5)],
                        "publisher": "P" * (MAX_PUBLISHER_LENGTH + 40),
                        "work_id": "openlibrary:/works/" + ("W" * (MAX_WORK_ID_LENGTH + 20)),
                        "cover_url": "https:///no-hostname.jpg",
                        "source": "manual",
                    },
                },
                "sessions": [],
            },
            # Authorless ISBN-less book matches existing authorless_manual
            {
                "record": {
                    "status": "to_read",
                    "book": {"isbn": None, "title": "Untitled Zine", "authors": []},
                },
                "sessions": [],
            },
            # ISBN row matches existing ISBN-less Cloud Mode book via match_key
            {
                "record": {
                    "status": "completed",
                    "book": {
                        "isbn": "9780044403371",
                        "title": "The Hobbit",
                        "authors": ["J.R.R. Tolkien"],
                    },
                },
                "sessions": [],
            },
        ],
    }

    parsed = parse_backup_json(json.dumps(payload))
    assert len(parsed.entries) == 3
    ed2, zine, hobbit = parsed.entries

    # Strict boolean parsing: string "false" must NOT be treated as True
    assert ed2.has_user_override is False
    assert "\x00" not in ed2.title
    assert len(ed2.authors) <= MAX_AUTHORS_COUNT
    assert all(len(a) <= MAX_AUTHOR_NAME_LENGTH and "\x00" not in a for a in ed2.authors)
    assert ed2.publisher is not None and len(ed2.publisher) <= MAX_PUBLISHER_LENGTH
    assert ed2.work_id is None
    assert ed2.cover_url is None
    assert any("work_id" in w for w in ed2.warnings)
    assert any("cover_url" in w for w in ed2.warnings)

    # Distinct ISBN edition does not collide with dune_ed1
    assert match_existing_backup_entry(ed2, by_isbn, by_match_key) is None
    # Authorless ISBN-less book deduplicates cleanly
    assert match_existing_backup_entry(zine, by_isbn, by_match_key) is authorless_manual
    # ISBN entry matches existing ISBN-less Cloud Mode record
    assert match_existing_backup_entry(hobbit, by_isbn, by_match_key) is cloud_isbnless
