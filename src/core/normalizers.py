import datetime
import re
import string
import unicodedata
from collections.abc import Sequence

from src.core.models import Book, BookFormat, LiteraryForm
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
_ISO_FULL_DATE_RE = re.compile(
    r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})"
    r"(?:[T\s]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:[Zz]|[+-]\d{2}:?\d{2})?)?$"
)
_ISO_YEAR_MONTH_RE = re.compile(r"^(\d{4})[-/.](\d{1,2})$")
_MONTH_YEAR_NUMERIC_RE = re.compile(r"^(\d{1,2})[-/.](\d{4})$")
_AMBIGUOUS_NUMERIC_DATE_RE = re.compile(r"^\d{1,2}[-/.]\d{1,2}[-/.]\d{4}$")
_PUBLISHED_PREFIX_RE = re.compile(r"^published\s+(?:(?:in|on)\s+)?")
_NAMED_MONTH_DAY_YEAR_RE = re.compile(
    rf"^({_MONTH_PATTERN})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})$"
)
_DAY_NAMED_MONTH_YEAR_RE = re.compile(
    rf"^(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+|de\s+)?({_MONTH_PATTERN})\.?,?\s+(?:de\s+)?(\d{{4}})$"
)
_NAMED_MONTH_YEAR_RE = re.compile(rf"^({_MONTH_PATTERN})\.?,?\s+(?:de\s+)?(\d{{4}})$")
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


_AUTHOR_SUFFIXES = frozenset({"jr", "sr", "ii", "iii", "iv", "v", "vi", "phd", "md", "esq", "dds"})


def normalize_author(raw: str) -> str:
    author = " ".join(raw.split())

    if author.count(",") == 1:
        last, first = (part.strip() for part in author.split(",", 1))
        suffix_check = re.sub(r"[^a-z]+", "", first.lower())
        if suffix_check in _AUTHOR_SUFFIXES:
            clean_name = last.strip(_AUTHOR_EDGE_CHARS)
            clean_suffix = first.lstrip(_AUTHOR_EDGE_CHARS).rstrip(_NON_PERIOD_EDGE_CHARS)
            if clean_name and clean_suffix:
                return f"{clean_name}, {clean_suffix}"
        last = last.strip(_AUTHOR_EDGE_CHARS)
        first = _strip_first_name_edges(first)
        if first and last:
            return f"{first} {last}"

    return _strip_first_name_edges(author)


def normalize_authors(authors: Sequence[str | None] | None) -> list[str]:
    if authors is None:
        return []

    normalized: list[str] = []
    seen: set[str] = set()
    for raw in authors:
        if not isinstance(raw, str):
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

    collapsed = " ".join(raw.split())
    if allow_fuzzy_year:
        collapsed = collapsed.strip("[]()?!.,; ")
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
    if allow_fuzzy_year:
        ascii_text = _PUBLISHED_PREFIX_RE.sub("", ascii_text).strip()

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


_EXPLICIT_FICTION_TERMS = frozenset({"fiction", "ficcion", "ficcao"})
_EXPLICIT_NON_FICTION_TERMS = frozenset({"non fiction", "nonfiction", "non ficcion", "no ficcion"})


def normalize_genres(
    raw_genres: Sequence[str | None] | None,
    *,
    preserve_explicit_broad: bool = False,
) -> list[str]:
    if raw_genres is None:
        return []

    matched: set[str] = set()
    explicit_broad: set[str] = set()
    has_unmatched_non_noisy = False

    for raw in raw_genres:
        if not isinstance(raw, str):
            continue
        normalized = _normalize_genre_text(raw)
        if not normalized or _is_noisy_genre_tag(normalized):
            continue

        if preserve_explicit_broad:
            if normalized == "other":
                explicit_broad.add("Other")
                continue
            if normalized in _EXPLICIT_FICTION_TERMS:
                explicit_broad.add("Fiction")
                continue
            if normalized in _EXPLICIT_NON_FICTION_TERMS:
                explicit_broad.add("Non-Fiction")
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

    if explicit_broad:
        matched.update(explicit_broad)

    if not matched and has_unmatched_non_noisy:
        return ["Other"]
    return sorted(matched)


def normalize_genre_filter(raw: str | None) -> str | None:
    """Resolve a user-supplied genre filter to a canonical genre name.

    Returns ``"Other"`` only when explicitly queried; unrecognized or noisy terms
    return ``None`` so repository queries return 0 matches instead of matching ``"Other"``.
    """
    if not isinstance(raw, str):
        return None
    normalized = _normalize_genre_text(raw)
    if not normalized or _is_noisy_genre_tag(normalized):
        return None
    if normalized == "other":
        return "Other"

    matched = _match_canonical_genres(normalized)
    if matched & _SPECIFIC_FICTION_GENRES:
        matched.discard("Fiction")
    if matched & _SPECIFIC_NON_FICTION_GENRES:
        matched.discard("Non-Fiction")
    if not matched:
        return None
    return sorted(matched)[0]


_PUBLISHER_EDGE_CHARS = string.whitespace + ",;:"
_UNKNOWN_LANGUAGE_CODES = frozenset({"und", "mul", "zxx", "unknown", "none", "n a", "na"})
# Standard ISO 639-1 2-letter codes (excluding 'na' which collides with 'N/A' in book metadata).
_ISO_639_1_CODES = frozenset(
    {
        "aa",
        "ab",
        "ae",
        "af",
        "ak",
        "am",
        "an",
        "ar",
        "as",
        "av",
        "ay",
        "az",
        "ba",
        "be",
        "bg",
        "bh",
        "bi",
        "bm",
        "bn",
        "bo",
        "br",
        "bs",
        "ca",
        "ce",
        "ch",
        "co",
        "cr",
        "cs",
        "cu",
        "cv",
        "cy",
        "da",
        "de",
        "dv",
        "dz",
        "ee",
        "el",
        "en",
        "eo",
        "es",
        "et",
        "eu",
        "fa",
        "ff",
        "fi",
        "fj",
        "fo",
        "fr",
        "fy",
        "ga",
        "gd",
        "gl",
        "gn",
        "gu",
        "gv",
        "ha",
        "he",
        "hi",
        "ho",
        "hr",
        "ht",
        "hu",
        "hy",
        "hz",
        "ia",
        "id",
        "ie",
        "ig",
        "ii",
        "ik",
        "io",
        "is",
        "it",
        "iu",
        "ja",
        "jv",
        "ka",
        "kg",
        "ki",
        "kj",
        "kk",
        "kl",
        "km",
        "kn",
        "ko",
        "kr",
        "ks",
        "ku",
        "kv",
        "kw",
        "ky",
        "la",
        "lb",
        "lg",
        "li",
        "ln",
        "lo",
        "lt",
        "lu",
        "lv",
        "mg",
        "mh",
        "mi",
        "mk",
        "ml",
        "mn",
        "mr",
        "ms",
        "mt",
        "my",
        "nb",
        "nd",
        "ne",
        "ng",
        "nl",
        "nn",
        "no",
        "nr",
        "nv",
        "ny",
        "oc",
        "oj",
        "om",
        "or",
        "os",
        "pa",
        "pi",
        "pl",
        "ps",
        "pt",
        "qu",
        "rm",
        "rn",
        "ro",
        "ru",
        "rw",
        "sa",
        "sc",
        "sd",
        "se",
        "sg",
        "si",
        "sk",
        "sl",
        "sm",
        "sn",
        "so",
        "sq",
        "sr",
        "ss",
        "st",
        "su",
        "sv",
        "sw",
        "ta",
        "te",
        "tg",
        "th",
        "ti",
        "tk",
        "tl",
        "tn",
        "to",
        "tr",
        "ts",
        "tt",
        "tw",
        "ty",
        "ug",
        "uk",
        "ur",
        "uz",
        "ve",
        "vi",
        "vo",
        "wa",
        "wo",
        "xh",
        "yi",
        "yo",
        "za",
        "zh",
        "zu",
    }
)
_LANGUAGE_ALIASES: dict[str, str] = {
    "eng": "en",
    "english": "en",
    "ingles": "en",
    "spa": "es",
    "spanish": "es",
    "espanol": "es",
    "castellano": "es",
    "fre": "fr",
    "fra": "fr",
    "french": "fr",
    "frances": "fr",
    "ger": "de",
    "deu": "de",
    "german": "de",
    "aleman": "de",
    "ita": "it",
    "italian": "it",
    "italiano": "it",
    "por": "pt",
    "portuguese": "pt",
    "portugues": "pt",
    "jpn": "ja",
    "japanese": "ja",
    "japones": "ja",
    "chi": "zh",
    "zho": "zh",
    "chinese": "zh",
    "chino": "zh",
    "rus": "ru",
    "russian": "ru",
    "ruso": "ru",
    "kor": "ko",
    "korean": "ko",
    "coreano": "ko",
    "dut": "nl",
    "nld": "nl",
    "dutch": "nl",
    "neerlandes": "nl",
    "pol": "pl",
    "polish": "pl",
    "polaco": "pl",
    "swe": "sv",
    "swedish": "sv",
    "sueco": "sv",
    "cat": "ca",
    "catalan": "ca",
    "glg": "gl",
    "galician": "gl",
    "gallego": "gl",
    "baq": "eu",
    "eus": "eu",
    "basque": "eu",
    "euskera": "eu",
    "ara": "ar",
    "arabic": "ar",
    "arabe": "ar",
    "lat": "la",
    "latin": "la",
    "gre": "el",
    "ell": "el",
    "greek": "el",
    "griego": "el",
    "tur": "tr",
    "turkish": "tr",
    "turco": "tr",
    "ukr": "uk",
    "ukrainian": "uk",
    "ucraniano": "uk",
    "hin": "hi",
    "hindi": "hi",
    "heb": "he",
    "hebrew": "he",
    "hebreo": "he",
    "cze": "cs",
    "ces": "cs",
    "czech": "cs",
    "dan": "da",
    "danish": "da",
    "fin": "fi",
    "finnish": "fi",
    "nor": "no",
    "nob": "no",
    "nno": "no",
    "norwegian": "no",
    "rum": "ro",
    "ron": "ro",
    "romanian": "ro",
    "hun": "hu",
    "hungarian": "hu",
}
_EDITION_NOISE_KEYWORDS = (
    "edition",
    "edicion",
    "illustrated",
    "ilustrada",
    "annotated",
    "unabridged",
    "abridged",
    "paperback",
    "hardcover",
    "deluxe",
    "collector",
    "anniversary",
    "reissue",
    "reprint",
    "classics",
    "bilingual",
    "complete",
    "spanish",
    "english",
    "french",
)
_EDITION_NOISE_RE = re.compile(
    r"\b(?:" + "|".join(re.escape(keyword) for keyword in _EDITION_NOISE_KEYWORDS) + r")\b"
)
_PARENTHETICAL_RE = re.compile(r"\(([^()]*)\)|\[([^\[\]]*)\]")
_LEADING_ARTICLE_RE = re.compile(r"^(?:the|a|an|el|la|los|las|un|una)\s+(.+)$")


def normalize_language(raw: str | None) -> str | None:
    if not isinstance(raw, str):
        return None

    cleaned = _strip_accents(raw).strip()
    if not cleaned:
        return None

    if "/languages/" in cleaned:
        cleaned = cleaned.rsplit("/", 1)[-1].strip()
    elif "/" in cleaned:
        return None

    if re.search(r"\d", cleaned):
        return None

    primary = re.split(r"[-_]", cleaned, maxsplit=1)[0].strip()
    normalized = re.sub(r"[^a-z]+", " ", primary).strip()
    if not normalized or normalized in _UNKNOWN_LANGUAGE_CODES:
        return None

    if normalized in _LANGUAGE_ALIASES:
        return _LANGUAGE_ALIASES[normalized]

    # For BCP-47 tags like "en-US", "zh-Hans", or "zh-Hans-CN", reject bogus suffixes
    # such as "no-such-lang".
    if normalized in _ISO_639_1_CODES:
        if "-" in cleaned or "_" in cleaned:
            rest = re.split(r"[-_]", cleaned, maxsplit=1)[1].strip()
            if not re.fullmatch(r"(?:[a-z]{2}|[a-z]{4}(?:[-_][a-z]{2})?)", rest):
                return None
        return normalized

    return None


def normalize_publisher(raw: str | None) -> str | None:
    if not isinstance(raw, str):
        return None
    cleaned = " ".join(raw.split()).strip(_PUBLISHER_EDGE_CHARS)
    return cleaned or None


_UNKNOWN_BOOK_FORMATS = frozenset({"unknown", "unknown binding", "none", "n a", "na"})
_BOOK_FORMAT_KEYWORDS: tuple[tuple[BookFormat, tuple[str, ...]], ...] = (
    (
        "audiobook",
        (
            "audiobook",
            "audio book",
            "audio cd",
            "audio cassette",
            "mp3",
            "spoken",
            "audiolibro",
            "sound recording",
            "audible",
        ),
    ),
    (
        "ebook",
        (
            "e book",
            "ebook",
            "electronic",
            "kindle",
            "epub",
            "digital",
            "pdf",
            "nook",
            "libro electronico",
        ),
    ),
    (
        "hardcover",
        (
            "hardcover",
            "hardback",
            "library binding",
            "cloth",
            "board book",
            "tapa dura",
            "cartone",
        ),
    ),
    (
        "paperback",
        (
            "paperback",
            "softcover",
            "mass market",
            "pocket",
            "tapa blanda",
            "rustica",
        ),
    ),
)
_PADDED_BOOK_FORMAT_KEYWORDS: tuple[tuple[BookFormat, tuple[str, ...]], ...] = tuple(
    (book_format, tuple(f" {_normalize_genre_text(keyword)} " for keyword in keywords))
    for book_format, keywords in _BOOK_FORMAT_KEYWORDS
)

_LITERARY_FORM_ALIASES: dict[str, LiteraryForm] = {
    "novel": "novel",
    "novela": "novel",
    "short stories": "short_stories",
    "short story": "short_stories",
    "cuentos": "short_stories",
    "relatos": "short_stories",
    "poetry": "poetry",
    "poem": "poetry",
    "poems": "poetry",
    "poesia": "poetry",
    "essay": "essay",
    "essays": "essay",
    "ensayo": "essay",
    "drama": "drama",
    "play": "drama",
    "plays": "drama",
    "teatro": "drama",
    "graphic novel": "graphic_novel",
    "graphic novels": "graphic_novel",
    "novela grafica": "graphic_novel",
    "comic": "graphic_novel",
    "comics": "graphic_novel",
    "manga": "graphic_novel",
    "biography": "biography",
    "autobiography": "biography",
    "memoir": "biography",
    "memoirs": "biography",
    "biografia": "biography",
    "non fiction": "non_fiction",
    "nonfiction": "non_fiction",
    "no ficcion": "non_fiction",
    "other": "other",
}


def normalize_literary_form(raw: str | None) -> LiteraryForm | None:
    if not isinstance(raw, str):
        return None
    normalized = _normalize_genre_text(raw)
    if not normalized:
        return None
    return _LITERARY_FORM_ALIASES.get(normalized)


def normalize_book_format(raw: str | None) -> BookFormat | None:
    if not isinstance(raw, str):
        return None
    normalized = _normalize_genre_text(raw)
    if not normalized or normalized in _UNKNOWN_BOOK_FORMATS:
        return None
    if normalized == "other":
        return "other"

    padded = f" {normalized} "
    for canonical, keywords in _PADDED_BOOK_FORMAT_KEYWORDS:
        if any(keyword in padded for keyword in keywords):
            return canonical
    return "other"


def normalize_work_key(raw: str | None) -> str | None:
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip().rstrip("/")
    if not cleaned:
        return None
    lowered = cleaned.lower()
    if lowered in {"/works", "openlibrary:/works"}:
        return None
    if lowered.startswith("openlibrary:/works/"):
        slug = cleaned[len("openlibrary:/works/") :].strip("/")
        return f"openlibrary:/works/{slug}" if slug else None
    if lowered.startswith("/works/"):
        slug = cleaned[len("/works/") :].strip("/")
        return f"openlibrary:/works/{slug}" if slug else None
    return cleaned


def _strip_edition_parentheticals(text: str) -> str:
    def _replace(match: re.Match[str]) -> str:
        inner = (match.group(1) or match.group(2) or "").strip()
        if _EDITION_NOISE_RE.search(inner):
            return " "
        return match.group(0)

    stripped = _PARENTHETICAL_RE.sub(_replace, text).strip()
    return stripped or text


def build_work_match_key(title: str | None, authors: Sequence[str | None] | None) -> str:
    clean_title = normalize_title(title)
    clean_authors = normalize_authors(authors)
    if clean_title == "Unknown title" or not clean_authors:
        return ""

    title_ascii = _strip_accents(clean_title)
    if ":" in title_ascii:
        before_colon = title_ascii.split(":", 1)[0].strip()
        if re.search(r"[a-z0-9]", before_colon):
            title_ascii = before_colon

    title_ascii = _strip_edition_parentheticals(title_ascii)
    normalized_title = re.sub(r"[^a-z0-9]+", " ", title_ascii).strip()
    article_match = _LEADING_ARTICLE_RE.fullmatch(normalized_title)
    if article_match:
        normalized_title = article_match.group(1).strip()

    normalized_author = re.sub(r"[^a-z0-9]+", " ", _strip_accents(clean_authors[0])).strip()
    if not normalized_title or not normalized_author:
        return ""

    return f"{normalized_title}|{normalized_author}"


def normalize_book(book: Book, *, preserve_explicit_broad: bool = False) -> Book:
    isbn: str | None
    if book.isbn is None or not isinstance(book.isbn, str) or not book.isbn.strip():
        isbn = None
    elif validate_isbn(book.isbn):
        isbn = to_isbn13(book.isbn)
    else:
        isbn = clean_isbn(book.isbn) or None

    cover_url = book.cover_url.strip() or None if isinstance(book.cover_url, str) else None
    created_by_user_id = (
        book.created_by_user_id.strip() or None
        if isinstance(book.created_by_user_id, str)
        else None
    )
    safe_page_count = (
        book.page_count
        if (
            not isinstance(book.page_count, bool)
            and isinstance(book.page_count, int)
            and 1 <= book.page_count <= 100_000
        )
        else None
    )
    safe_duration = (
        book.duration_minutes
        if (
            not isinstance(book.duration_minutes, bool)
            and isinstance(book.duration_minutes, int)
            and 1 <= book.duration_minutes <= 1_000_000
        )
        else None
    )
    return Book(
        isbn=isbn,
        title=normalize_title(book.title),
        authors=normalize_authors(book.authors),
        genres=normalize_genres(
            book.genres,
            preserve_explicit_broad=preserve_explicit_broad,
        ),
        publish_date=normalize_publish_date(book.publish_date),
        work_id=normalize_work_key(book.work_id),
        cover_url=cover_url,
        literary_form=normalize_literary_form(book.literary_form),
        format=normalize_book_format(book.format),
        language=normalize_language(book.language),
        publisher=normalize_publisher(book.publisher),
        page_count=safe_page_count,
        duration_minutes=safe_duration,
        source=book.source,
        created_by_user_id=created_by_user_id,
    )
