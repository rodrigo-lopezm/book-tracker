import pytest

from src.core.models import Book
from src.core.normalizers import (
    normalize_author,
    normalize_authors,
    normalize_book,
    normalize_genres,
    normalize_publish_date,
    normalize_title,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  The   Hobbit  ", "The Hobbit"),
        ("Dune", "Dune"),
        ("", "Unknown title"),
        ("   ", "Unknown title"),
        (None, "Unknown title"),
    ],
)
def test_normalize_title(raw, expected):
    assert normalize_title(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Frank   Herbert ", "Frank Herbert"),
        ("Frank Herbert.", "Frank Herbert"),
        ("Cher", "Cher"),
        ("Herbert, Frank", "Frank Herbert"),
        ("Herbert, Frank.", "Frank Herbert"),
        ("O'Reilly, Tim", "Tim O'Reilly"),
        ("Tolkien, J. R. R.", "J. R. R. Tolkien"),
        ('Tolkien, "J. R. R."', "J. R. R. Tolkien"),
        ("Tolkien, J.R.R.", "J.R.R. Tolkien"),
        ("Martin, George R. R.", "George R. R. Martin"),
        ("Le Guin, Ursula K.", "Ursula K. Le Guin"),
        ("Doe, John, Jr.", "Doe, John, Jr"),
        ("Smith,", "Smith"),
        (", John", "John"),
        (" , ", ""),
    ],
)
def test_normalize_author(raw, expected):
    assert normalize_author(raw) == expected


@pytest.mark.parametrize(
    ("authors", "expected"),
    [
        (None, []),
        ([], []),
        ([None, "   ", "", " , ", "---"], []),
        (
            ["Herbert, Frank", "Frank Herbert", "FRANK HERBERT", "  Ursula   Le Guin "],
            ["Frank Herbert", "Ursula Le Guin"],
        ),
        (
            ["Martin, George R. R.", "George R. R. Martin"],
            ["George R. R. Martin"],
        ),
    ],
)
def test_normalize_authors(authors, expected):
    assert normalize_authors(authors) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1965-08-01", "1965-08-01"),
        ("1965-8-1", "1965-08-01"),
        ("1965/08/01", "1965-08-01"),
        ("1965.08.01", "1965-08-01"),
        ("1965-08-01T00:00:00Z", "1965-08-01"),
        ("[1965-08-01.]", "1965-08-01"),
        ("2024-02-29", "2024-02-29"),
        ("August 1, 1965", "1965-08-01"),
        ("Aug. 1st, 1965", "1965-08-01"),
        ("Sept 15, 2020", "2020-09-15"),
        ("1 Aug 1965", "1965-08-01"),
        ("1st August 1965", "1965-08-01"),
        ("1 de agosto de 1965", "1965-08-01"),
        ("Published August 1, 1965", "1965-08-01"),
        ("Published on August 1, 1965", "1965-08-01"),
        ("1965-08", "1965-08"),
        ("1965/8", "1965-08"),
        ("08/1965", "1965-08"),
        ("08-1965", "1965-08"),
        ("August 1965", "1965-08"),
        ("Aug. 1965", "1965-08"),
        ("August, 1965", "1965-08"),
        ("[Aug 1965]", "1965-08"),
        ("agosto de 1965", "1965-08"),
        ("1954", "1954"),
        ("1954.", "1954"),
        ("c1965", "1965"),
        ("c. 1965", "1965"),
        ("© 1984", "1984"),
        ("[1979]", "1979"),
        ("1965?", "1965"),
        ("Published in 1965", "1965"),
        ("1965-1968", "1965"),
    ],
)
def test_normalize_publish_date_parses_valid_dates(raw, expected):
    assert normalize_publish_date(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "   ",
        "Unknown",
        "n.d.",
        "1st edition",
        "99999",
        "3000",
        "0999-01-01",
        "2024-02-30",
        "2023-02-29",
        "2024-13-01",
        "2024-00-01",
        "2024-00-00",
        "2024-13",
        "2024-00",
        "13/2024",
        "00/2024",
        "February 30, 2024",
        "31 April 2020",
        "01/02/2020",
        "12-05-1999",
    ],
)
def test_normalize_publish_date_rejects_invalid_or_ambiguous_dates(raw):
    assert normalize_publish_date(raw) is None


@pytest.mark.parametrize(
    ("raw_genres", "expected"),
    [
        (None, []),
        ([], []),
        (["   ", "---", None], []),
        (
            ["Fiction / Science Fiction / Cyberpunk"],
            ["Science Fiction"],
        ),
        (
            ["Fiction", "Science Fiction"],
            ["Science Fiction"],
        ),
        (
            ["Sci-Fi", "Cyberpunk", "Dystopian", "Space Opera"],
            ["Science Fiction"],
        ),
        (
            ["Grim", "Dark", "Gothic", "Horror"],
            ["Horror & Dark"],
        ),
        (
            ["Fiction / Dark Fantasy / Grimdark"],
            ["Fantasy", "Horror & Dark"],
        ),
        (
            ["Non-Fiction / Business & Economics"],
            ["Finance & Business"],
        ),
        (
            ["Non-Fiction", "No ficción"],
            ["Non-Fiction"],
        ),
        (
            ["Fiction", "Non-Fiction", "Fantasy", "History"],
            ["Fantasy", "History & Biography"],
        ),
        (
            ["History / Ancient", "Biography", "Computer Programming", "Ficción"],
            ["Fiction", "History & Biography", "Technology"],
        ),
        (
            ["Biographies", "Thrillers", "Computers", "Memoirs", "Crime"],
            ["History & Biography", "Mystery & Thriller", "Technology"],
        ),
        (
            ["Love stories", "Young Adult", "YA"],
            ["Romance", "Young Adult"],
        ),
        (
            ["Ficción / Ciencia ficción"],
            ["Science Fiction"],
        ),
        (
            ["Fantasy", "Middle-earth", "Hobbits", None],
            ["Fantasy"],
        ),
        (
            ["Protected DAISY", "In library", "Accessible book", "OverDrive", "Large type books"],
            [],
        ),
        (
            ["Unknown subject", "unknown subject", "Protected DAISY"],
            ["Other"],
        ),
        (
            ["Fantasy", "Fantasy / Epic", "Mystery & Thriller", "Classics"],
            ["Classics", "Fantasy", "Mystery & Thriller"],
        ),
    ],
)
def test_normalize_genres(raw_genres, expected):
    assert normalize_genres(raw_genres) == expected


def test_normalize_book_canonicalizes_all_filterable_fields():
    raw_book = Book(
        isbn="044-117 271-7",
        title="  Dune  ",
        authors=["Herbert, Frank", "Frank Herbert"],
        genres=["Fiction", "Grim", "Fiction / Science Fiction / Space Opera", "Protected DAISY"],
        publish_date="August 1, 1965",
        cover_url="  https://example.test/dune.jpg  ",
    )

    assert normalize_book(raw_book) == Book(
        isbn="9780441172719",
        title="Dune",
        authors=["Frank Herbert"],
        genres=["Horror & Dark", "Science Fiction"],
        publish_date="1965-08-01",
        cover_url="https://example.test/dune.jpg",
    )
