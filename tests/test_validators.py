import pytest

from src.core.validators import (
    VALID_BOOK_FORMATS,
    VALID_CATALOG_SOURCES,
    VALID_LITERARY_FORMS,
    VALID_READING_STATUSES,
    VALID_USER_TIERS,
    validate_book_format,
    validate_catalog_source,
    validate_duration_minutes,
    validate_literary_form,
    validate_optional_isbn,
    validate_page_count,
    validate_rating,
    validate_read_date,
    validate_reading_status,
    validate_rereads,
    validate_user_tier,
)


@pytest.mark.parametrize(
    "status",
    ["to_read", "reading", "completed", "abandoned"],
)
def test_validate_reading_status_accepts_canonical_values(status):
    assert validate_reading_status(status) == status


@pytest.mark.parametrize(
    ("status", "expected"),
    [(" READING ", "reading"), ("Completed", "completed"), ("\tTo_Read\n", "to_read")],
)
def test_validate_reading_status_normalizes_input(status, expected):
    assert validate_reading_status(status) == expected


@pytest.mark.parametrize("status", ["finished", "", "  ", "to read", "to-read", None, 123, True])
def test_validate_reading_status_rejects_invalid_values(status):
    with pytest.raises(ValueError):
        validate_reading_status(status)


@pytest.mark.parametrize("rating", [None, 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
def test_validate_rating_accepts_valid_values(rating):
    assert validate_rating(rating) == rating


@pytest.mark.parametrize("rating", [-1, 11, True, False, 2.5, "5", ""])
def test_validate_rating_rejects_invalid_values(rating):
    with pytest.raises(ValueError):
        validate_rating(rating)


@pytest.mark.parametrize("rereads", [0, 1, 10])
def test_validate_rereads_accepts_non_negative_integers(rereads):
    assert validate_rereads(rereads) == rereads


@pytest.mark.parametrize("rereads", [-1, True, False, 1.5, None, "0"])
def test_validate_rereads_rejects_invalid_values(rereads):
    with pytest.raises(ValueError):
        validate_rereads(rereads)


@pytest.mark.parametrize(
    ("read_date", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("2025-08-01", "2025-08-01"),
        ("August 1, 2025", "2025-08-01"),
        ("1 de agosto de 2025", "2025-08-01"),
        ("2025-08", "2025-08"),
        ("August 2025", "2025-08"),
        ("2025", "2025"),
    ],
)
def test_validate_read_date_normalizes_valid_or_blank_values(read_date, expected):
    assert validate_read_date(read_date) == expected


@pytest.mark.parametrize(
    "read_date",
    [
        "yesterday",
        "2024-02-30",
        "2023-02-29",
        "01/02/2020",
        "2024-2025",
        "not a date 2025",
        "2025-08-01 garbage text",
        "[2025]",
        "2025?",
        "(2025-08-01)",
        "Published in August 1, 2025",
        "3000",
        12345,
        True,
    ],
)
def test_validate_read_date_rejects_invalid_values(read_date):
    with pytest.raises(ValueError):
        validate_read_date(read_date)


def test_valid_reading_statuses_lists_the_canonical_values():
    assert VALID_READING_STATUSES == ("to_read", "reading", "completed", "abandoned")


def test_valid_book_formats_lists_the_canonical_values():
    assert VALID_BOOK_FORMATS == ("paperback", "hardcover", "ebook", "audiobook", "other")


def test_valid_literary_forms_sources_and_tiers_list_canonical_values():
    assert VALID_LITERARY_FORMS == (
        "novel",
        "short_stories",
        "poetry",
        "essay",
        "drama",
        "graphic_novel",
        "biography",
        "non_fiction",
        "other",
    )
    assert VALID_CATALOG_SOURCES == ("open_library", "google_books", "manual")
    assert VALID_USER_TIERS == ("free", "pro", "self_hosted")


@pytest.mark.parametrize(
    ("raw_isbn", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("0441172717", "9780441172719"),
        ("0-441-17271-7", "9780441172719"),
        ("978-0-441-17271-9", "9780441172719"),
    ],
)
def test_validate_optional_isbn_normalizes_valid_or_blank_values(raw_isbn, expected):
    assert validate_optional_isbn(raw_isbn) == expected


@pytest.mark.parametrize("raw_isbn", ["not-an-isbn", "1234567890", 9780441172719, True])
def test_validate_optional_isbn_rejects_invalid_values(raw_isbn):
    with pytest.raises(ValueError):
        validate_optional_isbn(raw_isbn)


@pytest.mark.parametrize(
    ("raw_format", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("Paperback", "paperback"),
        (" paperback ", "paperback"),
        ("HARDCOVER", "hardcover"),
        ("E-book", "ebook"),
        ("ebook", "ebook"),
        ("e book", "ebook"),
        ("Audiobook", "audiobook"),
        ("audio book", "audiobook"),
        ("Other", "other"),
        (" other ", "other"),
    ],
)
def test_validate_book_format_normalizes_valid_or_blank_values(raw_format, expected):
    assert validate_book_format(raw_format) == expected


@pytest.mark.parametrize("raw_format", ["Scroll", "PDF", "Mass Market", 123, True, False])
def test_validate_book_format_rejects_invalid_values(raw_format):
    with pytest.raises(ValueError):
        validate_book_format(raw_format)


@pytest.mark.parametrize(
    ("raw_form", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("novel", "novel"),
        ("  Novel  ", "novel"),
        ("Short Stories", "short_stories"),
        ("short-stories", "short_stories"),
        ("short_stories", "short_stories"),
        ("Poetry", "poetry"),
        ("Essay", "essay"),
        ("Essays", "essay"),
        ("Drama", "drama"),
        ("Graphic Novel", "graphic_novel"),
        ("graphic-novel", "graphic_novel"),
        ("Biography", "biography"),
        ("Memoir", "biography"),
        ("Non-Fiction", "non_fiction"),
        ("nonfiction", "non_fiction"),
        ("Other", "other"),
    ],
)
def test_validate_literary_form_normalizes_valid_or_blank_values(raw_form, expected):
    assert validate_literary_form(raw_form) == expected


@pytest.mark.parametrize("raw_form", ["epic_fanfic", ",,,", "Scroll", 123, True])
def test_validate_literary_form_rejects_invalid_values(raw_form):
    with pytest.raises(ValueError):
        validate_literary_form(raw_form)


@pytest.mark.parametrize("pages", [None, 1, 320, 1200])
def test_validate_page_count_accepts_positive_or_none(pages):
    assert validate_page_count(pages) == pages


@pytest.mark.parametrize("pages", [0, -10, 100_001, 2_147_483_648, True, False, 12.5, "300"])
def test_validate_page_count_rejects_invalid_values(pages):
    with pytest.raises(ValueError):
        validate_page_count(pages)


@pytest.mark.parametrize("minutes", [None, 1, 45, 720])
def test_validate_duration_minutes_accepts_positive_or_none(minutes):
    assert validate_duration_minutes(minutes) == minutes


@pytest.mark.parametrize("minutes", [0, -5, 1_000_001, 2_147_483_648, True, False, 60.5, "120"])
def test_validate_duration_minutes_rejects_invalid_values(minutes):
    with pytest.raises(ValueError):
        validate_duration_minutes(minutes)


@pytest.mark.parametrize(
    ("raw_source", "expected"),
    [
        ("open_library", "open_library"),
        (" OPEN_LIBRARY ", "open_library"),
        ("google_books", "google_books"),
        ("manual", "manual"),
    ],
)
def test_validate_catalog_source_accepts_valid_values(raw_source, expected):
    assert validate_catalog_source(raw_source) == expected


@pytest.mark.parametrize("raw_source", ["", "goodreads", None, 123])
def test_validate_catalog_source_rejects_invalid_values(raw_source):
    with pytest.raises(ValueError):
        validate_catalog_source(raw_source)


@pytest.mark.parametrize(
    ("raw_tier", "expected"),
    [
        ("free", "free"),
        (" PRO ", "pro"),
        ("self_hosted", "self_hosted"),
    ],
)
def test_validate_user_tier_accepts_valid_values(raw_tier, expected):
    assert validate_user_tier(raw_tier) == expected


@pytest.mark.parametrize("raw_tier", ["", "enterprise", None, True])
def test_validate_user_tier_rejects_invalid_values(raw_tier):
    with pytest.raises(ValueError):
        validate_user_tier(raw_tier)


def test_reading_session_validators_and_progress_computation():
    from src.core.models import compute_reading_progress
    from src.core.validators import (
        MAX_SESSION_CHAPTER_LENGTH,
        MAX_SESSION_NOTES_LENGTH,
        validate_current_page,
        validate_pages_read,
        validate_reading_session_fields,
        validate_session_chapter,
        validate_session_date,
        validate_session_notes,
    )

    assert validate_session_date(" 2026-05-14 ") == "2026-05-14"
    for bad_date in ("2026", "2026-05", "2026-02-30", "2025-02-29", "May 14, 2026", "", 20260514):
        with pytest.raises(ValueError):
            validate_session_date(bad_date)  # type: ignore[arg-type]

    assert validate_pages_read(None) is None
    assert validate_pages_read(25) == 25
    for bad_pages in (0, -5, 100_001, 2_147_483_648, True, False, 12.5, "10"):
        with pytest.raises(ValueError):
            validate_pages_read(bad_pages)  # type: ignore[arg-type]

    assert validate_current_page(None) is None
    assert validate_current_page(0) == 0
    assert validate_current_page(142) == 142
    for bad_page in (-1, 100_001, 2_147_483_648, True, False, 10.5, "10"):
        with pytest.raises(ValueError):
            validate_current_page(bad_page)  # type: ignore[arg-type]

    assert validate_session_chapter("  Chapter 4  ") == "Chapter 4"
    assert validate_session_chapter("   ") is None
    with pytest.raises(ValueError):
        validate_session_chapter("x" * (MAX_SESSION_CHAPTER_LENGTH + 1))

    assert validate_session_notes("  Great pacing  ") == "Great pacing"
    assert validate_session_notes("  ") is None
    with pytest.raises(ValueError):
        validate_session_notes("x" * (MAX_SESSION_NOTES_LENGTH + 1))

    # Reject completely empty session (only session_date provided)
    with pytest.raises(ValueError, match="at least one"):
        validate_reading_session_fields(session_date="2026-05-14")

    # Accepts valid session with any single detail
    validated = validate_reading_session_fields(
        session_date="2026-05-14",
        pages_read=30,
        current_page=150,
        duration_minutes=45,
        current_chapter="  Ch. 5 ",
        notes="  Good twist ",
    )
    assert validated == ("2026-05-14", 30, 150, 45, "Ch. 5", "Good twist")

    # Progress calculation: print uses latest_page when present, capped at 100.0
    print_progress = compute_reading_progress(
        session_count=2,
        latest_page=206,
        latest_chapter="Ch. 6",
        total_pages_logged=100,
        total_minutes_logged=90,
        last_session_date="2026-05-14",
        book_format="paperback",
        page_count=412,
        duration_minutes=None,
    )
    assert print_progress.progress_percent == 50.0

    # Fallback to total_pages_logged when latest_page is None, capped at 100%
    fallback_progress = compute_reading_progress(
        session_count=3,
        latest_page=None,
        latest_chapter=None,
        total_pages_logged=500,
        total_minutes_logged=0,
        last_session_date="2026-05-14",
        book_format="ebook",
        page_count=400,
        duration_minutes=None,
    )
    assert fallback_progress.progress_percent == 100.0

    # Audiobook uses total_minutes_logged / duration_minutes
    audio_progress = compute_reading_progress(
        session_count=2,
        latest_page=None,
        latest_chapter="Part 2",
        total_pages_logged=0,
        total_minutes_logged=150,
        last_session_date="2026-05-14",
        book_format="audiobook",
        page_count=None,
        duration_minutes=600,
    )
    assert audio_progress.progress_percent == 25.0


def test_user_auth_validators() -> None:
    from src.core.validators import (
        MAX_PASSWORD_LENGTH,
        normalize_display_name,
        normalize_email,
        normalize_username,
        validate_oauth_provider,
        validate_password,
        validate_user_role,
    )

    assert validate_user_role(" USER ") == "user"
    assert validate_user_role("Admin") == "admin"
    with pytest.raises(ValueError):
        validate_user_role("superuser")

    assert validate_oauth_provider(" GitHub ") == "github"
    assert validate_oauth_provider("GOOGLE") == "google"
    with pytest.raises(ValueError):
        validate_oauth_provider("discord")

    assert normalize_email("  Ada@Example.COM ") == "ada@example.com"
    assert normalize_email("   ") is None
    assert normalize_email(None) is None
    with pytest.raises(ValueError):
        normalize_email("not-an-email")

    assert normalize_display_name("  Ada   Lovelace \n") == "Ada Lovelace"
    assert normalize_display_name("   ") is None
    assert len(normalize_display_name("A" * 200) or "") == 120

    assert normalize_username("  Ada_Lovelace.42 ") == "ada_lovelace.42"
    assert normalize_username("abc") == "abc"
    assert normalize_username("a-b.c_9") == "a-b.c_9"
    for bad_username in (
        "",
        "ab",
        "a" * 33,
        ".leading",
        "trailing-",
        "_under",
        "has space",
        "user@host",
        "ñandú",
        123,
    ):
        with pytest.raises(ValueError):
            normalize_username(bad_username)  # type: ignore[arg-type]

    assert validate_password("correct horse battery staple") == "correct horse battery staple"
    assert validate_password("12345678") == "12345678"
    for bad_password in (
        "",
        "short77",
        " " * 10,
        "a" * (MAX_PASSWORD_LENGTH + 1),
        "bad\x00pass12",
        "bad\npass12",
        "bad\x7fpass12",
        12345678,
    ):
        with pytest.raises(ValueError):
            validate_password(bad_password)  # type: ignore[arg-type]
