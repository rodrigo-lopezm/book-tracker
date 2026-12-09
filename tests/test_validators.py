import pytest

from src.core.validators import (
    VALID_READING_STATUSES,
    validate_rating,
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


def test_valid_reading_statuses_lists_the_canonical_values():
    assert VALID_READING_STATUSES == ("to_read", "reading", "completed", "abandoned")
