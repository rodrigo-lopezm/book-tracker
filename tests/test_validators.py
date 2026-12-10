import pytest

from src.core.validators import (
    VALID_BOOK_FORMATS,
    VALID_READING_STATUSES,
    validate_book_format,
    validate_rating,
    validate_read_date,
    validate_reading_status,
    validate_rereads,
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


@pytest.mark.parametrize("rating", [None, 1, 2, 3, 4, 5])
def test_validate_rating_accepts_valid_values(rating):
    assert validate_rating(rating) == rating


@pytest.mark.parametrize("rating", [0, 6, -1, True, False, 2.5, "5", ""])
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
    assert VALID_BOOK_FORMATS == ("Paperback", "Hardcover", "E-book", "Audiobook", "Other")


@pytest.mark.parametrize(
    ("raw_format", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("Paperback", "Paperback"),
        (" paperback ", "Paperback"),
        ("HARDCOVER", "Hardcover"),
        ("E-book", "E-book"),
        ("ebook", "E-book"),
        ("e book", "E-book"),
        ("Audiobook", "Audiobook"),
        ("audio book", "Audiobook"),
        ("Other", "Other"),
        (" other ", "Other"),
    ],
)
def test_validate_book_format_normalizes_valid_or_blank_values(raw_format, expected):
    assert validate_book_format(raw_format) == expected


@pytest.mark.parametrize("raw_format", ["Scroll", "PDF", "Mass Market", 123, True, False])
def test_validate_book_format_rejects_invalid_values(raw_format):
    with pytest.raises(ValueError):
        validate_book_format(raw_format)
