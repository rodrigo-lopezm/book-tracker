import re
import unicodedata
from urllib.parse import urlsplit

from src.core.models import (
    BookFormat,
    CatalogSource,
    LiteraryForm,
    OAuthProvider,
    ReadingStatus,
    ShelfColor,
    UserRole,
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
VALID_USER_ROLES: tuple[UserRole, ...] = (
    "user",
    "admin",
)
VALID_OAUTH_PROVIDERS: tuple[OAuthProvider, ...] = (
    "github",
    "google",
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


MAX_PAGE_NUMBER = 100_000
MAX_DURATION_MINUTES = 1_000_000
MAX_REREADS = 10_000
MAX_DB_ID = 2_147_483_647
MAX_PAGE_OFFSET = 1_000_000
MAX_NOTES_LENGTH = 10_000
MAX_COVER_URL_LENGTH = 2_048


def validate_page_count(page_count: int | None) -> int | None:
    if page_count is None:
        return None
    if (
        isinstance(page_count, bool)
        or not isinstance(page_count, int)
        or page_count <= 0
        or page_count > MAX_PAGE_NUMBER
    ):
        raise ValueError(
            f"Page count must be a positive integer up to {MAX_PAGE_NUMBER:,}, or None."
        )
    return page_count


def validate_duration_minutes(duration_minutes: int | None) -> int | None:
    if duration_minutes is None:
        return None
    if (
        isinstance(duration_minutes, bool)
        or not isinstance(duration_minutes, int)
        or duration_minutes <= 0
        or duration_minutes > MAX_DURATION_MINUTES
    ):
        raise ValueError(
            f"Duration minutes must be a positive integer up to {MAX_DURATION_MINUTES:,}, or None."
        )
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


def validate_user_role(role: str) -> UserRole:
    if not isinstance(role, str):
        raise ValueError("User role must be a string.")

    normalized = role.strip().lower()
    for valid_role in VALID_USER_ROLES:
        if normalized == valid_role:
            return valid_role

    allowed = ", ".join(VALID_USER_ROLES)
    raise ValueError(f"Invalid user role {role!r}; expected one of: {allowed}.")


def validate_oauth_provider(provider: str) -> OAuthProvider:
    if not isinstance(provider, str):
        raise ValueError("OAuth provider must be a string.")

    normalized = provider.strip().lower()
    for valid_provider in VALID_OAUTH_PROVIDERS:
        if normalized == valid_provider:
            return valid_provider

    allowed = ", ".join(VALID_OAUTH_PROVIDERS)
    raise ValueError(f"Invalid OAuth provider {provider!r}; expected one of: {allowed}.")


MAX_EMAIL_LENGTH = 320
MAX_DISPLAY_NAME_LENGTH = 120
MIN_USERNAME_LENGTH = 3
MAX_USERNAME_LENGTH = 32
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
_BASIC_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_USERNAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9._-]{1,30}[a-z0-9])$", re.ASCII)


def normalize_username(username: str) -> str:
    if not isinstance(username, str):
        raise ValueError("Username must be a string.")
    cleaned = username.strip().lower()
    if (
        len(cleaned) < MIN_USERNAME_LENGTH
        or len(cleaned) > MAX_USERNAME_LENGTH
        or not _USERNAME_RE.match(cleaned)
    ):
        raise ValueError(
            f"Username must be {MIN_USERNAME_LENGTH}-{MAX_USERNAME_LENGTH} characters using "
            "letters, numbers, dots, hyphens, or underscores (starting and ending with a letter "
            "or number)."
        )
    return cleaned


def validate_password(password: str) -> str:
    if not isinstance(password, str):
        raise ValueError("Password must be a string.")
    if len(password) < MIN_PASSWORD_LENGTH or len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must be between {MIN_PASSWORD_LENGTH} and {MAX_PASSWORD_LENGTH} characters."
        )
    if not password.strip():
        raise ValueError("Password cannot be blank whitespace.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in password):
        raise ValueError("Password cannot contain control characters.")
    return password


def normalize_email(email: str | None) -> str | None:
    if email is None:
        return None
    if not isinstance(email, str):
        raise ValueError("Email must be a string or None.")
    cleaned = email.strip().lower()
    if not cleaned:
        return None
    if len(cleaned) > MAX_EMAIL_LENGTH or not _BASIC_EMAIL_RE.match(cleaned):
        raise ValueError(f"Invalid email address {email!r}.")
    return cleaned


def normalize_display_name(display_name: str | None) -> str | None:
    if display_name is None:
        return None
    if not isinstance(display_name, str):
        raise ValueError("Display name must be a string or None.")
    cleaned = " ".join(display_name.split())
    if not cleaned:
        return None
    return cleaned[:MAX_DISPLAY_NAME_LENGTH]


def validate_rating(rating: int | None) -> int | None:
    if rating is None:
        return None
    if isinstance(rating, bool) or not isinstance(rating, int) or not 0 <= rating <= 10:
        raise ValueError("Rating must be an integer from 0 to 10, or None.")
    return rating


def validate_rereads(rereads: int) -> int:
    if (
        isinstance(rereads, bool)
        or not isinstance(rereads, int)
        or rereads < 0
        or rereads > MAX_REREADS
    ):
        raise ValueError(f"Rereads must be a non-negative integer (at most {MAX_REREADS:,}).")
    return rereads


def validate_notes(notes: str | None) -> str | None:
    if notes is None:
        return None
    if not isinstance(notes, str):
        raise ValueError("Notes must be a string or None.")
    cleaned = notes.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_NOTES_LENGTH:
        raise ValueError(f"Notes must be at most {MAX_NOTES_LENGTH:,} characters.")
    return cleaned


def validate_cover_url(value: str | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("cover_url must be a string or None.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_COVER_URL_LENGTH:
        raise ValueError(f"cover_url must be at most {MAX_COVER_URL_LENGTH} characters.")
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc or not parsed.hostname:
        raise ValueError("cover_url must be an http:// or https:// URL.")
    return cleaned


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


MAX_SESSION_CHAPTER_LENGTH = 200
MAX_SESSION_NOTES_LENGTH = 4_000
MIN_SESSION_YEAR = 1900
MAX_SESSION_YEAR = 2999
_ISO_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$", re.ASCII)


def validate_session_date(session_date: str) -> str:
    if not isinstance(session_date, str):
        raise ValueError("Session date must be a string in YYYY-MM-DD format.")
    stripped = session_date.strip()
    if not _ISO_DAY_RE.match(stripped):
        raise ValueError(f"Invalid session date {session_date!r}; expected YYYY-MM-DD.")
    try:
        from datetime import date

        parsed = date.fromisoformat(stripped)
    except ValueError as exc:
        raise ValueError(
            f"Invalid calendar session date {session_date!r}; expected YYYY-MM-DD."
        ) from exc
    if not (MIN_SESSION_YEAR <= parsed.year <= MAX_SESSION_YEAR):
        raise ValueError(
            f"Session date year must be between {MIN_SESSION_YEAR} and {MAX_SESSION_YEAR}."
        )
    return parsed.isoformat()


def validate_pages_read(pages_read: int | None) -> int | None:
    if pages_read is None:
        return None
    if (
        isinstance(pages_read, bool)
        or not isinstance(pages_read, int)
        or pages_read <= 0
        or pages_read > MAX_PAGE_NUMBER
    ):
        raise ValueError(
            f"Pages read must be a positive integer up to {MAX_PAGE_NUMBER:,}, or None."
        )
    return pages_read


def validate_current_page(current_page: int | None) -> int | None:
    if current_page is None:
        return None
    if (
        isinstance(current_page, bool)
        or not isinstance(current_page, int)
        or current_page < 0
        or current_page > MAX_PAGE_NUMBER
    ):
        raise ValueError(
            f"Current page must be a non-negative integer up to {MAX_PAGE_NUMBER:,}, or None."
        )
    return current_page


def validate_session_chapter(current_chapter: str | None) -> str | None:
    if current_chapter is None:
        return None
    if not isinstance(current_chapter, str):
        raise ValueError("Current chapter must be a string or None.")
    cleaned = " ".join(current_chapter.split())
    if not cleaned:
        return None
    if len(cleaned) > MAX_SESSION_CHAPTER_LENGTH:
        raise ValueError(
            f"Current chapter must be at most {MAX_SESSION_CHAPTER_LENGTH} characters."
        )
    return cleaned


def validate_session_notes(notes: str | None) -> str | None:
    if notes is None:
        return None
    if not isinstance(notes, str):
        raise ValueError("Session notes must be a string or None.")
    cleaned = notes.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_SESSION_NOTES_LENGTH:
        raise ValueError(f"Session notes must be at most {MAX_SESSION_NOTES_LENGTH} characters.")
    return cleaned


def validate_reading_session_fields(
    *,
    session_date: str,
    pages_read: int | None = None,
    current_page: int | None = None,
    duration_minutes: int | None = None,
    current_chapter: str | None = None,
    notes: str | None = None,
) -> tuple[str, int | None, int | None, int | None, str | None, str | None]:
    valid_date = validate_session_date(session_date)
    valid_pages = validate_pages_read(pages_read)
    valid_current_page = validate_current_page(current_page)
    valid_duration = validate_duration_minutes(duration_minutes)
    valid_chapter = validate_session_chapter(current_chapter)
    valid_notes = validate_session_notes(notes)
    if (
        valid_pages is None
        and valid_current_page is None
        and valid_duration is None
        and valid_chapter is None
        and valid_notes is None
    ):
        raise ValueError(
            "A reading session must include at least one of pages_read, current_page, "
            "duration_minutes, current_chapter, or notes."
        )
    return (
        valid_date,
        valid_pages,
        valid_current_page,
        valid_duration,
        valid_chapter,
        valid_notes,
    )


MIN_GOAL_YEAR = 1900
MAX_GOAL_YEAR = 2999
MAX_GOAL_BOOKS = 10_000
MAX_GOAL_PAGES = 10_000_000
MAX_GOAL_LISTENING_MINUTES = 525_600


def validate_goal_year(year: int) -> int:
    if (
        isinstance(year, bool)
        or not isinstance(year, int)
        or not (MIN_GOAL_YEAR <= year <= MAX_GOAL_YEAR)
    ):
        raise ValueError(
            f"Goal year must be an integer between {MIN_GOAL_YEAR} and {MAX_GOAL_YEAR}."
        )
    return year


def validate_target_books(value: int | None) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= MAX_GOAL_BOOKS):
        raise ValueError(
            f"Target books must be a positive integer up to {MAX_GOAL_BOOKS:,}, or None."
        )
    return value


def validate_target_pages(value: int | None) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not (1 <= value <= MAX_GOAL_PAGES):
        raise ValueError(
            f"Target pages must be a positive integer up to {MAX_GOAL_PAGES:,}, or None."
        )
    return value


def validate_target_listening_minutes(value: int | None) -> int | None:
    if value is None:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not (1 <= value <= MAX_GOAL_LISTENING_MINUTES)
    ):
        raise ValueError(
            "Target listening minutes must be a positive integer up to "
            f"{MAX_GOAL_LISTENING_MINUTES:,}, or None."
        )
    return value


def validate_reading_goal_fields(
    *,
    year: int,
    target_books: int | None = None,
    target_pages: int | None = None,
    target_listening_minutes: int | None = None,
) -> tuple[int, int | None, int | None, int | None]:
    return (
        validate_goal_year(year),
        validate_target_books(target_books),
        validate_target_pages(target_pages),
        validate_target_listening_minutes(target_listening_minutes),
    )


VALID_SHELF_COLORS: tuple[ShelfColor, ...] = (
    "sage",
    "amber",
    "terracotta",
    "slate",
    "plum",
    "ocean",
)
MAX_SHELF_NAME_LENGTH = 60
MAX_SHELF_SLUG_LENGTH = 80
MAX_SHELVES_PER_USER = 100
MAX_SHELVES_PER_BOOK = 50
MAX_LENT_TO_LENGTH = 120
MAX_QUOTE_TEXT_LENGTH = 2_000
MAX_QUOTE_CHAPTER_LENGTH = 200
MAX_QUOTE_NOTE_LENGTH = 1_000


def validate_shelf_name(name: str) -> str:
    if not isinstance(name, str):
        raise ValueError("Shelf name must be a string.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in name):
        raise ValueError("Shelf name cannot contain control characters.")
    cleaned = " ".join(name.split())
    if not cleaned:
        raise ValueError("Shelf name cannot be empty.")
    if len(cleaned) > MAX_SHELF_NAME_LENGTH:
        raise ValueError(f"Shelf name must be at most {MAX_SHELF_NAME_LENGTH} characters.")
    return cleaned


def slugify_shelf_name(name: str) -> str:
    cleaned = validate_shelf_name(name)
    ascii_norm = (
        unicodedata.normalize("NFKD", cleaned).encode("ascii", "ignore").decode("ascii").lower()
    )
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_norm).strip("-")
    if not slug:
        # Preserve non-Latin shelf names (e.g., Japanese, Greek, Cyrillic) deterministically.
        unicode_norm = unicodedata.normalize("NFKC", cleaned).casefold()
        slug = re.sub(r"[^\w]+", "-", unicode_norm, flags=re.UNICODE).strip("-_")
    if not slug:
        raise ValueError("Shelf name must include at least one letter or number.")
    return slug[:MAX_SHELF_SLUG_LENGTH]


def validate_shelf_color(color: str | None) -> ShelfColor | None:
    if color is None:
        return None
    if not isinstance(color, str):
        raise ValueError("Shelf color must be a string or None.")
    cleaned = color.strip().lower()
    if not cleaned:
        return None
    for valid_color in VALID_SHELF_COLORS:
        if cleaned == valid_color:
            return valid_color
    allowed = ", ".join(VALID_SHELF_COLORS)
    raise ValueError(f"Invalid shelf color {color!r}; expected one of: {allowed}.")


def validate_lent_to(lent_to: str | None) -> str | None:
    if lent_to is None:
        return None
    if not isinstance(lent_to, str):
        raise ValueError("lent_to must be a string or None.")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in lent_to):
        raise ValueError("lent_to cannot contain control characters.")
    cleaned = " ".join(lent_to.split())
    if not cleaned:
        return None
    if len(cleaned) > MAX_LENT_TO_LENGTH:
        raise ValueError(f"lent_to must be at most {MAX_LENT_TO_LENGTH} characters.")
    return cleaned


def validate_lent_date(lent_date: str | None) -> str | None:
    if lent_date is None:
        return None
    if not isinstance(lent_date, str):
        raise ValueError("lent_date must be a string in YYYY-MM-DD format or None.")
    if not lent_date.strip():
        return None
    return validate_session_date(lent_date)


def validate_quote_text(quote_text: str) -> str:
    if not isinstance(quote_text, str):
        raise ValueError("Quote text must be a string.")
    cleaned = quote_text.replace("\x00", "").strip()
    if not cleaned:
        raise ValueError("Quote text cannot be empty.")
    if len(cleaned) > MAX_QUOTE_TEXT_LENGTH:
        raise ValueError(f"Quote text must be at most {MAX_QUOTE_TEXT_LENGTH:,} characters.")
    return cleaned


def validate_quote_page_number(page_number: int | None) -> int | None:
    if page_number is None:
        return None
    if (
        isinstance(page_number, bool)
        or not isinstance(page_number, int)
        or page_number <= 0
        or page_number > MAX_PAGE_NUMBER
    ):
        raise ValueError(
            f"Quote page number must be a positive integer up to {MAX_PAGE_NUMBER:,}, or None."
        )
    return page_number


def validate_quote_chapter(chapter: str | None) -> str | None:
    if chapter is None:
        return None
    if not isinstance(chapter, str):
        raise ValueError("Quote chapter must be a string or None.")
    cleaned = " ".join(chapter.replace("\x00", "").split())
    if not cleaned:
        return None
    if len(cleaned) > MAX_QUOTE_CHAPTER_LENGTH:
        raise ValueError(f"Quote chapter must be at most {MAX_QUOTE_CHAPTER_LENGTH} characters.")
    return cleaned


def validate_quote_note(note: str | None) -> str | None:
    if note is None:
        return None
    if not isinstance(note, str):
        raise ValueError("Quote note must be a string or None.")
    cleaned = note.replace("\x00", "").strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_QUOTE_NOTE_LENGTH:
        raise ValueError(f"Quote note must be at most {MAX_QUOTE_NOTE_LENGTH:,} characters.")
    return cleaned


def validate_book_quote_fields(
    *,
    quote_text: str,
    page_number: int | None = None,
    chapter: str | None = None,
    note: str | None = None,
) -> tuple[str, int | None, str | None, str | None]:
    return (
        validate_quote_text(quote_text),
        validate_quote_page_number(page_number),
        validate_quote_chapter(chapter),
        validate_quote_note(note),
    )
