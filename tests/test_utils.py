import pytest

from src.core.utils import clean_isbn, validate_isbn


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("978-0-04-440337-1", "9780044403371"),
        (" 044-117 271-7 ", "0441172717"),
    ],
)
def test_clean_isbn(raw, expected):
    assert clean_isbn(raw) == expected


@pytest.mark.parametrize(
    "isbn",
    ["978-0-04-440337-1", "044-117 271-7", "080442957X", "080442957x"],
)
def test_validate_isbn_accepts_valid_isbn(isbn):
    assert validate_isbn(isbn)


@pytest.mark.parametrize("isbn", ["1234567890", "123", "9780044403370"])
def test_validate_isbn_rejects_invalid_isbn(isbn):
    assert not validate_isbn(isbn)
