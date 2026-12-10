from src.core.models import BookFormat, ReadingStatus
from src.core.normalizers import normalize_date

VALID_READING_STATUSES: tuple[ReadingStatus, ...] = (
    "to_read",
    "reading",
    "completed",
    "abandoned",
)
VALID_BOOK_FORMATS: tuple[BookFormat, ...] = (
    "Paperback",
    "Hardcover",
    "E-book",
    "Audiobook",
    "Other",
)
_BOOK_FORMAT_LOOKUP: dict[str, BookFormat] = {
    "paperback": "Paperback",
    "hardcover": "Hardcover",
    "e-book": "E-book",
    "ebook": "E-book",
    "e book": "E-book",
    "audiobook": "Audiobook",
    "audio book": "Audiobook",
    "other": "Other",
}


def validate_reading_status(status: str) -> ReadingStatus:
    if not isinstance(status, str):
        raise ValueError("Reading status must be a string.")

    normalized = status.strip().lower()
    for valid_status in VALID_READING_STATUSES:
        if normalized == valid_status:
            return valid_status

    allowed = ", ".join(VALID_READING_STATUSES)
    raise ValueError(f"Invalid reading status {status!r}; expected one of: {allowed}.")


def validate_book_format(book_format: str | None) -> BookFormat | None:
    if book_format is None:
        return None
    if not isinstance(book_format, str):
        raise ValueError("Format must be a string or None.")

    cleaned = " ".join(book_format.split()).lower()
    if not cleaned:
        return None

    canonical = _BOOK_FORMAT_LOOKUP.get(cleaned)
    if canonical is not None:
        return canonical

    allowed = ", ".join(VALID_BOOK_FORMATS)
    raise ValueError(f"Invalid format {book_format!r}; expected one of: {allowed}.")


def validate_rating(rating: int | None) -> int | None:
    if rating is None:
        return None
    if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
        raise ValueError("Rating must be an integer from 1 to 5, or None.")
    return rating


def validate_rereads(rereads: int) -> int:
    if isinstance(rereads, bool) or not isinstance(rereads, int) or rereads < 0:
        raise ValueError("Rereads must be a non-negative integer.")
    return rereads


def validate_read_date(read_date: str | None) -> str | None:
    if read_date is None:
        return None
    if not isinstance(read_date, str):
        raise ValueError("Read date must be a string or None.")

    stripped = read_date.strip()
    if not stripped:
        return None

    normalized = normalize_date(stripped, allow_fuzzy_year=False)
    if normalized is None:
        raise ValueError(
            f"Invalid read date {read_date!r}; expected an unambiguous date (e.g., YYYY-MM-DD)."
        )
    return normalized
