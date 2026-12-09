import datetime
import re
import string
import unicodedata
from collections.abc import Sequence

from src.core.models import Book
from src.core.utils import clean_isbn, to_isbn13, validate_isbn

_AUTHOR_EDGE_CHARS = string.punctuation + string.whitespace
_NON_PERIOD_EDGE_CHARS = string.punctuation.replace(".", "") + string.whitespace
_TRAILING_INITIAL_PATTERN = re.compile(r"(?:^|[\s.])[^\W\d_]\.$")

_MIN_PUBLISH_YEAR = 1000
_MAX_PUBLISH_YEAR = 2999
_MONTH_NAMES: dict[str, int] = {
    "jan": 1,
    "january": 1,
    "ene": 1,
    "enero": 1,
    "feb": 2,
    "february": 2,
    "febrero": 2,
    "mar": 3,
    "march": 3,
    "marzo": 3,
    "apr": 4,
    "april": 4,
    "abr": 4,
    "abril": 4,
    "may": 5,
    "mayo": 5,
    "jun": 6,
    "june": 6,
    "junio": 6,
    "jul": 7,
    "july": 7,
    "julio": 7,
    "aug": 8,
    "august": 8,
    "ago": 8,
    "agosto": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "septiembre": 9,
    "setiembre": 9,
    "oct": 10,
    "october": 10,
    "octubre": 10,
    "nov": 11,
    "november": 11,
    "noviembre": 11,
    "dec": 12,
    "december": 12,
    "dic": 12,
    "diciembre": 12,
}
_MONTH_PATTERN = "|".join(sorted(_MONTH_NAMES, key=len, reverse=True))
_ISO_FULL_DATE_RE = re.compile(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T\s].*)?$")
_ISO_YEAR_MONTH_RE = re.compile(r"^(\d{4})[-/.](\d{1,2})$")
_MONTH_YEAR_NUMERIC_RE = re.compile(r"^(\d{1,2})[-/.](\d{4})$")
_AMBIGUOUS_NUMERIC_DATE_RE = re.compile(r"^\d{1,2}[-/.]\d{1,2}[-/.]\d{4}$")
_NAMED_MONTH_DAY_YEAR_RE = re.compile(
    rf"^(?:published\s+(?:in\s+|on\s+)?)?({_MONTH_PATTERN})\.?\s+"
    r"(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$"
)
_DAY_NAMED_MONTH_YEAR_RE = re.compile(
    rf"^(?:published\s+(?:in\s+|on\s+)?)?(\d{{1,2}})(?:st|nd|rd|th)?\s+"
    rf"(?:of\s+|de\s+)?({_MONTH_PATTERN})\.?,?\s+(?:de\s+)?(\d{{4}})$"
)
_NAMED_MONTH_YEAR_RE = re.compile(
    rf"^(?:published\s+(?:in\s+|on\s+)?)?({_MONTH_PATTERN})\.?,?\s+(?:de\s+)?(\d{{4}})$"
)
_YEAR_RE = re.compile(r"(?<!\d)(\d{4})(?!\d)")

_NOISY_GENRE_TAGS = (
    "protected daisy",
    "in library",
    "accessible book",
    "overdrive",
    "large type books",
)
_GENRE_KEYWORDS = (
    (
        "Science Fiction",
        (
            "science fiction",
            "science ficcion",
            "ciencia ficcion",
            "sci fi",
            "scifi",
            "cyberpunk",
            "space opera",
            "dystopian",
            "dystopia",
            "hard sf",
            "time travel",
        ),
    ),
    (
        "Fantasy",
        (
            "fantasy",
            "fantasies",
            "fantasia",
            "epic fantasy",
            "high fantasy",
            "urban fantasy",
            "sword and sorcery",
            "magic",
            "magical realism",
        ),
    ),
    (
        "Horror & Dark",
        (
            "horror",
            "grim",
            "grimdark",
            "dark",
            "gothic",
            "macabre",
            "occult",
            "supernatural",
            "terror",
        ),
    ),
    (
        "Mystery & Thriller",
        (
            "mystery",
            "mysteries",
            "thriller",
            "thrillers",
            "detective",
            "detectives",
            "suspense",
            "crime",
            "noir",
            "espionage",
            "whodunit",
            "policiaca",
            "misterio",
        ),
    ),
    (
        "Romance",
        ("romance", "romances", "love stories", "love story", "romantic", "romantica"),
    ),
    (
        "Young Adult",
        ("young adult", "ya", "teen", "teens", "juvenile", "coming of age", "juvenil"),
    ),
    (
        "Classics",
        ("classic", "classics", "clasico", "clasicos", "literary classics"),
    ),
    (
        "History & Biography",
        (
            "history",
            "histories",
            "historical",
            "biography",
            "biographies",
            "autobiography",
            "autobiographies",
            "memoir",
            "memoirs",
            "historia",
            "biografia",
        ),
    ),
    (
        "Finance & Business",
        (
            "finance",
            "business",
            "businesses",
            "economics",
            "economy",
            "investing",
            "investment",
            "personal finance",
            "entrepreneurship",
            "management",
            "finanzas",
            "negocios",
            "economia",
        ),
    ),
    (
        "Technology",
        (
            "technology",
            "technologies",
            "computer",
            "computers",
            "computing",
            "programming",
            "software",
            "engineering",
            "data science",
            "artificial intelligence",
            "tecnologia",
            "informatica",
        ),
    ),
    (
        "Non-Fiction",
        ("non fiction", "nonfiction", "non ficcion", "no ficcion", "essays", "essay", "ensayo"),
    ),
)
_GENERIC_FICTION_RE = re.compile(r"(?<!\bnon )(?<!\bno )\b(?:fiction|ficcion|ficcao)\b")
_SPECIFIC_FICTION_GENRES = frozenset(
    {
        "Classics",
        "Fantasy",
        "Horror & Dark",
        "Mystery & Thriller",
        "Romance",
        "Science Fiction",
        "Young Adult",
    }
)
_SPECIFIC_NON_FICTION_GENRES = frozenset(
    {
        "Finance & Business",
        "History & Biography",
        "Technology",
    }
)


def _strip_accents(raw: str) -> str:
    decomposed = unicodedata.normalize("NFKD", raw.casefold())
    return "".join(character for character in decomposed if not unicodedata.combining(character))


def _normalize_genre_text(raw: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _strip_accents(raw)).strip()


_PADDED_NOISY_GENRE_TAGS = tuple(f" {_normalize_genre_text(tag)} " for tag in _NOISY_GENRE_TAGS)
_PADDED_GENRE_KEYWORDS = tuple(
    (genre, tuple(f" {_normalize_genre_text(keyword)} " for keyword in keywords))
    for genre, keywords in _GENRE_KEYWORDS
)


def _strip_first_name_edges(first: str) -> str:
    candidate = first.lstrip(_AUTHOR_EDGE_CHARS).rstrip(_NON_PERIOD_EDGE_CHARS)
    if _TRAILING_INITIAL_PATTERN.search(candidate):
        return candidate
    return candidate.rstrip(_AUTHOR_EDGE_CHARS)


def normalize_title(raw: str | None) -> str:
    if not isinstance(raw, str):
        return "Unknown title"
    cleaned = " ".join(raw.split())
    return cleaned or "Unknown title"


def normalize_author(raw: str) -> str:
    author = " ".join(raw.split())

    if author.count(",") == 1:
        last, first = (part.strip() for part in author.split(",", 1))
        last = last.strip(_AUTHOR_EDGE_CHARS)
        first = _strip_first_name_edges(first)
        if first and last:
            return f"{first} {last}"

    return author.strip(_AUTHOR_EDGE_CHARS)


def normalize_authors(authors: Sequence[str | None] | None) -> list[str]:
    if authors is None:
        return []

    normalized: list[str] = []
    seen: set[str] = set()
    for raw in authors:
        if raw is None:
            continue
        author = normalize_author(raw)
        key = author.casefold()
        if author and key not in seen:
            normalized.append(author)
            seen.add(key)
    return normalized


def _format_full_date(year: int, month: int, day: int) -> str | None:
    if not _MIN_PUBLISH_YEAR <= year <= _MAX_PUBLISH_YEAR:
        return None
    try:
        parsed = datetime.date(year, month, day)
    except ValueError:
        return None
    return parsed.isoformat()


def _format_year_month(year: int, month: int) -> str | None:
    if not _MIN_PUBLISH_YEAR <= year <= _MAX_PUBLISH_YEAR or not 1 <= month <= 12:
        return None
    return f"{year:04d}-{month:02d}"


_EXACT_YEAR_RE = re.compile(r"^(\d{4})$")


def normalize_date(raw: str | None, *, allow_fuzzy_year: bool = False) -> str | None:
    if not isinstance(raw, str):
        return None

    collapsed = " ".join(raw.split()).strip("[]()?!.,; ")
    if not collapsed:
        return None

    iso_full = _ISO_FULL_DATE_RE.fullmatch(collapsed)
    if iso_full:
        year, month, day = (int(group) for group in iso_full.groups())
        return _format_full_date(year, month, day)

    iso_year_month = _ISO_YEAR_MONTH_RE.fullmatch(collapsed)
    if iso_year_month:
        year, month = (int(group) for group in iso_year_month.groups())
        return _format_year_month(year, month)

    month_year_numeric = _MONTH_YEAR_NUMERIC_RE.fullmatch(collapsed)
    if month_year_numeric:
        month, year = (int(group) for group in month_year_numeric.groups())
        return _format_year_month(year, month)

    if _AMBIGUOUS_NUMERIC_DATE_RE.fullmatch(collapsed):
        return None

    ascii_text = " ".join(_strip_accents(collapsed).split())

    named_mdy = _NAMED_MONTH_DAY_YEAR_RE.fullmatch(ascii_text)
    if named_mdy:
        month_name, day_str, year_str = named_mdy.groups()
        return _format_full_date(int(year_str), _MONTH_NAMES[month_name], int(day_str))

    named_dmy = _DAY_NAMED_MONTH_YEAR_RE.fullmatch(ascii_text)
    if named_dmy:
        day_str, month_name, year_str = named_dmy.groups()
        return _format_full_date(int(year_str), _MONTH_NAMES[month_name], int(day_str))

    named_my = _NAMED_MONTH_YEAR_RE.fullmatch(ascii_text)
    if named_my:
        month_name, year_str = named_my.groups()
        return _format_year_month(int(year_str), _MONTH_NAMES[month_name])

    exact_year = _EXACT_YEAR_RE.fullmatch(ascii_text)
    if exact_year:
        year = int(exact_year.group(1))
        if _MIN_PUBLISH_YEAR <= year <= _MAX_PUBLISH_YEAR:
            return f"{year:04d}"
        return None

    if allow_fuzzy_year:
        for match in _YEAR_RE.finditer(ascii_text):
            year = int(match.group(1))
            if _MIN_PUBLISH_YEAR <= year <= _MAX_PUBLISH_YEAR:
                return f"{year:04d}"

    return None


def normalize_publish_date(raw: str | None) -> str | None:
    return normalize_date(raw, allow_fuzzy_year=True)


def _match_canonical_genres(normalized: str) -> set[str]:
    padded = f" {normalized} "
    matched = {
        genre
        for genre, keywords in _PADDED_GENRE_KEYWORDS
        if any(keyword in padded for keyword in keywords)
    }
    if _GENERIC_FICTION_RE.search(normalized):
        matched.add("Fiction")
    return matched


def _is_noisy_genre_tag(normalized: str) -> bool:
    padded = f" {normalized} "
    return any(noise in padded for noise in _PADDED_NOISY_GENRE_TAGS)


def normalize_genres(raw_genres: Sequence[str | None] | None) -> list[str]:
    if raw_genres is None:
        return []

    matched: set[str] = set()
    has_unmatched_non_noisy = False

    for raw in raw_genres:
        if raw is None:
            continue
        normalized = _normalize_genre_text(raw)
        if not normalized or _is_noisy_genre_tag(normalized):
            continue

        tag_genres = _match_canonical_genres(normalized)
        if not tag_genres:
            has_unmatched_non_noisy = True
        else:
            matched.update(tag_genres)

    if matched & _SPECIFIC_FICTION_GENRES:
        matched.discard("Fiction")
    if matched & _SPECIFIC_NON_FICTION_GENRES:
        matched.discard("Non-Fiction")

    if not matched and has_unmatched_non_noisy:
        return ["Other"]
    return sorted(matched)


def normalize_book(book: Book) -> Book:
    isbn = to_isbn13(book.isbn) if validate_isbn(book.isbn) else clean_isbn(book.isbn)
    cover_url = book.cover_url.strip() or None if isinstance(book.cover_url, str) else None
    return Book(
        isbn=isbn,
        title=normalize_title(book.title),
        authors=normalize_authors(book.authors),
        genres=normalize_genres(book.genres),
        publish_date=normalize_publish_date(book.publish_date),
        work_id=book.work_id,
        cover_url=cover_url,
        literary_form=book.literary_form,
    )
