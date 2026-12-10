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


@pytest.mark.parametrize("pages", [0, -10, True, False, 12.5, "300"])
def test_validate_page_count_rejects_invalid_values(pages):
    with pytest.raises(ValueError):
        validate_page_count(pages)


@pytest.mark.parametrize("minutes", [None, 1, 45, 720])
def test_validate_duration_minutes_accepts_positive_or_none(minutes):
    assert validate_duration_minutes(minutes) == minutes


@pytest.mark.parametrize("minutes", [0, -5, True, False, 60.5, "120"])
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
