import pytest

from src.core.models import Book
from src.core.normalizers import (
    build_work_match_key,
    normalize_author,
    normalize_authors,
    normalize_book,
    normalize_book_format,
    normalize_genre_filter,
    normalize_genres,
    normalize_language,
    normalize_literary_form,
    normalize_publish_date,
    normalize_publisher,
    normalize_title,
    normalize_work_key,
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


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("/languages/eng", "en"),
        ("/languages/spa", "es"),
        ("/languages/fre", "fr"),
        ("/languages/ger", "de"),
        ("/languages/und", None),
        ("en", "en"),
        ("EN-US", "en"),
        ("pt_BR", "pt"),
        ("Español", "es"),
        ("English", "en"),
        ("catalán", "ca"),
        ("unknown", None),
        ("klingon", None),
    ],
)
def test_normalize_language(raw, expected):
    assert normalize_language(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("  Ace Books  ", "Ace Books"),
        ("Penguin Books Inc.", "Penguin Books Inc."),
        ("  Debolsillo, ", "Debolsillo"),
        ("George Allen & Unwin;", "George Allen & Unwin"),
    ],
)
def test_normalize_publisher(raw, expected):
    assert normalize_publisher(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, None),
        ("", None),
        ("   ", None),
        ("/works/", None),
        ("openlibrary:/works/", None),
        ("/works/OL262758W", "openlibrary:/works/OL262758W"),
        (" /works/OL262758W/ ", "openlibrary:/works/OL262758W"),
        ("OpenLibrary:/works/OL262758W", "openlibrary:/works/OL262758W"),
        ("OPENLIBRARY:/WORKS/OL262758W", "openlibrary:/works/OL262758W"),
        ("custom:work-1", "custom:work-1"),
    ],
)
def test_normalize_work_key(raw, expected):
    assert normalize_work_key(raw) == expected


def test_build_work_match_key_converges_across_editions_and_rejects_incomplete():
    assert build_work_match_key(
        "The Hobbit: Or There and Back Again",
        ["Tolkien, J. R. R."],
    ) == build_work_match_key(
        "Hobbit (Illustrated Edition)",
        ["J.R.R. Tolkien"],
    )
    assert build_work_match_key("Lost (The Expedition)", ["Frank Herbert"]) == (
        "lost the expedition|frank herbert"
    )
    assert build_work_match_key("El Quijote", ["Miguel de Cervantes"]) == (
        "quijote|miguel de cervantes"
    )
    assert build_work_match_key("1984", ["George Orwell"]) != build_work_match_key(
        "Animal Farm",
        ["George Orwell"],
    )
    assert build_work_match_key("", ["George Orwell"]) == ""
    assert build_work_match_key("Unknown title", ["George Orwell"]) == ""
    assert build_work_match_key("1984", []) == ""


def test_normalize_author_preserves_trailing_initial_period():
    assert normalize_author("Ursula K.") == "Ursula K."
    assert normalize_author("Frank Herbert.") == "Frank Herbert"


def test_normalize_book_canonicalizes_all_filterable_fields():
    raw_book = Book(
        isbn="044-117 271-7",
        title="  Dune  ",
        authors=["Herbert, Frank", "Frank Herbert"],
        genres=["Fiction", "Grim", "Fiction / Science Fiction / Space Opera", "Protected DAISY"],
        publish_date="August 1, 1965",
        work_id="/works/OL893415W",
        cover_url="  https://example.test/dune.jpg  ",
        literary_form="  Novel,  ",
        format="Mass Market Paperback",  # type: ignore[arg-type]
        language="/languages/eng",
        publisher="  Chilton Books, ",
    )

    assert normalize_book(raw_book) == Book(
        isbn="9780441172719",
        title="Dune",
        authors=["Frank Herbert"],
        genres=["Horror & Dark", "Science Fiction"],
        publish_date="1965-08-01",
        work_id="openlibrary:/works/OL893415W",
        cover_url="https://example.test/dune.jpg",
        literary_form="Novel",
        format="Paperback",
        language="en",
        publisher="Chilton Books",
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Science Fiction", "Science Fiction"),
        ("sci-fi", "Science Fiction"),
        ("grim", "Horror & Dark"),
        ("Fiction", "Fiction"),
        ("Non-Fiction", "Non-Fiction"),
        ("Non-Fiction / History", "History & Biography"),
        ("Other", "Other"),
        ("  other  ", "Other"),
        ("Poetry", None),
        ("Cooking", None),
        ("Protected DAISY", None),
        ("", None),
        ("   ", None),
        (None, None),
    ],
)
def test_normalize_genre_filter(raw, expected):
    assert normalize_genre_filter(raw) == expected


def test_build_work_match_key_rejects_punctuation_only_title_or_author() -> None:
    assert build_work_match_key("!!!", ["Frank Herbert"]) == ""
    assert build_work_match_key("Dune", ["---"]) == ""


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Novel  ", "Novel"),
        ("Short   Stories,", "Short Stories"),
        ("Graphic Novel;", "Graphic Novel"),
        ("   ", None),
        (",,,", None),
        (None, None),
    ],
)
def test_normalize_literary_form(raw, expected):
    assert normalize_literary_form(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Paperback", "Paperback"),
        ("Mass Market Paperback", "Paperback"),
        ("Tapa blanda", "Paperback"),
        ("Hardcover", "Hardcover"),
        ("Library Binding", "Hardcover"),
        ("Tapa dura", "Hardcover"),
        ("E-book", "E-book"),
        ("Electronic resource", "E-book"),
        ("Kindle Edition", "E-book"),
        ("Audiobook", "Audiobook"),
        ("Audio CD", "Audiobook"),
        ("Electronic Audiobook", "Audiobook"),
        ("Other", "Other"),
        ("Spiral-bound", "Other"),
        ("Unknown Binding", None),
        ("unknown", None),
        ("", None),
        (None, None),
    ],
)
def test_normalize_book_format(raw, expected):
    assert normalize_book_format(raw) == expected
