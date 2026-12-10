import re

from src.core.models import (
    BookFormat,
    CatalogSource,
    LiteraryForm,
    ReadingStatus,
    UserTier,
)
from src.core.normalizers import normalize_date
from src.core.utils import to_isbn13, validate_isbn

VALID_READING_STATUSES: tuple[ReadingStatus, ...] = (
    "to_read",
    "reading",
    "completed",
    "abandoned",
)
VALID_LITERARY_FORMS: tuple[LiteraryForm, ...] = (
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
VALID_BOOK_FORMATS: tuple[BookFormat, ...] = (
    "paperback",
    "hardcover",
    "ebook",
    "audiobook",
    "other",
)
VALID_CATALOG_SOURCES: tuple[CatalogSource, ...] = (
    "open_library",
    "google_books",
    "manual",
)
VALID_USER_TIERS: tuple[UserTier, ...] = (
    "free",
    "pro",
    "self_hosted",
)

_LITERARY_FORM_LOOKUP: dict[str, LiteraryForm] = {
    "novel": "novel",
    "short stories": "short_stories",
    "short story": "short_stories",
    "poetry": "poetry",
    "poem": "poetry",
    "poems": "poetry",
    "essay": "essay",
    "essays": "essay",
    "drama": "drama",
    "play": "drama",
    "plays": "drama",
    "graphic novel": "graphic_novel",
    "graphic novels": "graphic_novel",
    "comic": "graphic_novel",
    "comics": "graphic_novel",
    "manga": "graphic_novel",
    "biography": "biography",
    "autobiography": "biography",
    "memoir": "biography",
    "memoirs": "biography",
    "non fiction": "non_fiction",
    "nonfiction": "non_fiction",
    "other": "other",
}
_BOOK_FORMAT_LOOKUP: dict[str, BookFormat] = {
    "paperback": "paperback",
    "hardcover": "hardcover",
    "e-book": "ebook",
    "ebook": "ebook",
    "e book": "ebook",
    "audiobook": "audiobook",
    "audio book": "audiobook",
    "other": "other",
}


def validate_optional_isbn(isbn: str | None) -> str | None:
    if isbn is None:
        return None
    if not isinstance(isbn, str):
        raise ValueError("ISBN must be a string or None.")

    stripped = isbn.strip()
    if not stripped:
        return None
    if not validate_isbn(stripped):
        raise ValueError(f"Invalid ISBN {isbn!r}; expected a valid ISBN-10 or ISBN-13, or None.")
    return to_isbn13(stripped)


def validate_reading_status(status: str) -> ReadingStatus:
    if not isinstance(status, str):
        raise ValueError("Reading status must be a string.")

    normalized = status.strip().lower()
    for valid_status in VALID_READING_STATUSES:
        if normalized == valid_status:
            return valid_status

    allowed = ", ".join(VALID_READING_STATUSES)
    raise ValueError(f"Invalid reading status {status!r}; expected one of: {allowed}.")


def validate_literary_form(literary_form: str | None) -> LiteraryForm | None:
    if literary_form is None:
        return None
    if not isinstance(literary_form, str):
        raise ValueError("Literary form must be a string or None.")

    if not literary_form.strip():
        return None

    cleaned = re.sub(r"[-_]+", " ", literary_form.strip().strip(",;:").lower())
    cleaned = " ".join(cleaned.split())
    canonical = _LITERARY_FORM_LOOKUP.get(cleaned)
    if canonical is not None:
        return canonical

    allowed = ", ".join(VALID_LITERARY_FORMS)
    raise ValueError(f"Invalid literary form {literary_form!r}; expected one of: {allowed}.")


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


def validate_page_count(page_count: int | None) -> int | None:
    if page_count is None:
        return None
    if isinstance(page_count, bool) or not isinstance(page_count, int) or page_count <= 0:
        raise ValueError("Page count must be a positive integer, or None.")
    return page_count


def validate_duration_minutes(duration_minutes: int | None) -> int | None:
    if duration_minutes is None:
        return None
    if (
        isinstance(duration_minutes, bool)
        or not isinstance(duration_minutes, int)
        or duration_minutes <= 0
    ):
        raise ValueError("Duration minutes must be a positive integer, or None.")
    return duration_minutes


def validate_catalog_source(source: str) -> CatalogSource:
    if not isinstance(source, str):
        raise ValueError("Catalog source must be a string.")

    normalized = source.strip().lower()
    for valid_source in VALID_CATALOG_SOURCES:
        if normalized == valid_source:
            return valid_source

    allowed = ", ".join(VALID_CATALOG_SOURCES)
    raise ValueError(f"Invalid catalog source {source!r}; expected one of: {allowed}.")


def validate_user_tier(tier: str) -> UserTier:
    if not isinstance(tier, str):
        raise ValueError("User tier must be a string.")

    normalized = tier.strip().lower()
    for valid_tier in VALID_USER_TIERS:
        if normalized == valid_tier:
            return valid_tier

    allowed = ", ".join(VALID_USER_TIERS)
    raise ValueError(f"Invalid user tier {tier!r}; expected one of: {allowed}.")


def validate_rating(rating: int | None) -> int | None:
    if rating is None:
        return None
    if isinstance(rating, bool) or not isinstance(rating, int) or not 0 <= rating <= 10:
        raise ValueError("Rating must be an integer from 0 to 10, or None.")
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
