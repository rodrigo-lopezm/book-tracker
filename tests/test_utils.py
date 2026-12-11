import pytest

from src.core.utils import clean_isbn, to_isbn13, validate_isbn


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("978-0-04-440337-1", "9780044403371"),
        (" 044-117 271-7 ", "0441172717"),
        ("080442957x", "080442957X"),
        ("\t978-0-04\u00a0440337-1\n", "9780044403371"),
    ],
)
def test_clean_isbn(raw, expected):
    assert clean_isbn(raw) == expected


@pytest.mark.parametrize(
    "isbn",
    [
        "978-0-04-440337-1",
        "044-117 271-7",
        "080442957X",
        "080442957x",
        "\t978-0-04\u00a0440337-1\n",
    ],
)
def test_validate_isbn_accepts_valid_isbn(isbn):
    assert validate_isbn(isbn)


@pytest.mark.parametrize(
    "isbn",
    [
        "",
        "1234567890",
        "123",
        "9780044403370",
        "080442957Y",
        "978004440337A",
        "²" * 10,
        "²" * 13,
        "٢" * 13,
        None,
        9780044403371,
    ],
)
def test_validate_isbn_rejects_invalid_isbn(isbn):
    assert not validate_isbn(isbn)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("044-117 271-7", "9780441172719"),
        ("080442957X", "9780804429573"),
        ("080442957x", "9780804429573"),
        ("0201633612", "9780201633610"),  # check digit 0 wrap-around
        ("978-0-04-440337-1", "9780044403371"),
    ],
)
def test_to_isbn13_converts_or_preserves_valid_isbn(raw, expected):
    assert to_isbn13(raw) == expected


@pytest.mark.parametrize("isbn", ["1234567890", "9780044403370", "", None, 9780044403371])
def test_to_isbn13_rejects_invalid_isbn(isbn):
    with pytest.raises(ValueError):
        to_isbn13(isbn)
