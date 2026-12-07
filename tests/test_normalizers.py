import pytest

from src.core.normalizers import normalize_author, normalize_authors, normalize_genres


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Frank   Herbert ", "Frank Herbert"),
        ("Herbert, Frank", "Frank Herbert"),
        ("Tolkien, J. R. R.", "J. R. R. Tolkien"),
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
        ([None, "   ", ""], []),
        (
            ["Herbert, Frank", "Frank Herbert", "FRANK HERBERT", "  Ursula   Le Guin "],
            ["Frank Herbert", "Ursula Le Guin"],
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
        (
            ["Fiction / Science Fiction / Cyberpunk"],
            ["Science Fiction"],
        ),
        (
            ["Non-Fiction / Business & Economics"],
            ["Finance & Business"],
        ),
        (
            ["Ficción / Ciencia ficción"],
            ["Science Fiction"],
        ),
        (
            ["Protected DAISY", "In library", "Accessible book", "OverDrive"],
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
