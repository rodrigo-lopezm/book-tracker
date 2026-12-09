import pytest

from src.core.normalizers import normalize_author, normalize_authors, normalize_genres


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
            ["Sci-Fi", "Cyberpunk", "Science Fiction"],
            ["Science Fiction"],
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
            ["History / Ancient", "Biography", "Computer Programming", "Ficción"],
            ["History & Biography", "Technology", "Fiction"],
        ),
        (
            ["Biographies", "Thrillers", "Computers", "Memoirs"],
            ["History & Biography", "Mystery & Thriller", "Technology"],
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
            ["Fantasy", "Mystery & Thriller", "Classics"],
        ),
    ],
)
def test_normalize_genres(raw_genres, expected):
    assert normalize_genres(raw_genres) == expected
