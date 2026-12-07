import re
import string
import unicodedata
from collections.abc import Sequence

_AUTHOR_EDGE_CHARS = string.punctuation + string.whitespace
_NON_PERIOD_EDGE_CHARS = string.punctuation.replace(".", "") + string.whitespace
_INITIALS_PATTERN = re.compile(r"(?:[a-z]\.\s*)+", re.IGNORECASE)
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
        ("science fiction", "science ficcion", "ciencia ficcion", "sci fi", "scifi", "cyberpunk"),
    ),
    ("Fantasy", ("fantasy", "fantasia")),
    ("Mystery & Thriller", ("mystery", "thriller", "detective", "suspense")),
    ("History & Biography", ("history", "biography", "memoir")),
    (
        "Finance & Business",
        ("finance", "business", "economics", "investing", "personal finance"),
    ),
    ("Technology", ("technology", "computer", "programming", "engineering")),
    ("Classics", ("classic", "classics")),
    ("Non-Fiction", ("non fiction", "nonfiction", "non ficcion", "no ficcion")),
    ("Fiction", ("fiction", "ficcion", "ficcao")),
)


def normalize_author(raw: str) -> str:
    author = " ".join(raw.split())

    if author.count(",") == 1:
        last, first = (part.strip() for part in author.split(",", 1))
        last = last.strip(_AUTHOR_EDGE_CHARS)
        edge_chars = (
            _NON_PERIOD_EDGE_CHARS if _INITIALS_PATTERN.fullmatch(first) else _AUTHOR_EDGE_CHARS
        )
        first = first.strip(edge_chars)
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


def _normalize_genre_text(raw: str) -> str:
    decomposed = unicodedata.normalize("NFKD", raw.casefold())
    without_accents = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    return re.sub(r"[^a-z0-9]+", " ", without_accents).strip()


def _genre_for_tag(raw: str) -> str | None:
    normalized = _normalize_genre_text(raw)
    if not normalized:
        return None

    padded = f" {normalized} "
    if any(f" {_normalize_genre_text(noise)} " in padded for noise in _NOISY_GENRE_TAGS):
        return None

    for genre, keywords in _GENRE_KEYWORDS:
        if any(f" {_normalize_genre_text(keyword)} " in padded for keyword in keywords):
            return genre
    return "Other"


def normalize_genres(raw_genres: Sequence[str] | None) -> list[str]:
    if raw_genres is None:
        return []

    genres: list[str] = []
    seen: set[str] = set()
    for raw in raw_genres:
        genre = _genre_for_tag(raw)
        if genre is not None and genre not in seen:
            genres.append(genre)
            seen.add(genre)
    return genres
