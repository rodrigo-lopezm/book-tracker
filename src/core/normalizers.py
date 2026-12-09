import re
import string
import unicodedata
from collections.abc import Sequence

_AUTHOR_EDGE_CHARS = string.punctuation + string.whitespace
_NON_PERIOD_EDGE_CHARS = string.punctuation.replace(".", "") + string.whitespace
_TRAILING_INITIAL_PATTERN = re.compile(r"(?:^|[\s.])[^\W\d_]\.$")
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
    ("Fantasy", ("fantasy", "fantasies", "fantasia")),
    (
        "Mystery & Thriller",
        ("mystery", "mysteries", "thriller", "thrillers", "detective", "detectives", "suspense"),
    ),
    (
        "History & Biography",
        ("history", "histories", "biography", "biographies", "memoir", "memoirs"),
    ),
    (
        "Finance & Business",
        ("finance", "business", "businesses", "economics", "investing", "personal finance"),
    ),
    (
        "Technology",
        ("technology", "technologies", "computer", "computers", "programming", "engineering"),
    ),
    ("Classics", ("classic", "classics")),
    ("Non-Fiction", ("non fiction", "nonfiction", "non ficcion", "no ficcion")),
    ("Fiction", ("fiction", "ficcion", "ficcao")),
)


def _normalize_genre_text(raw: str) -> str:
    decomposed = unicodedata.normalize("NFKD", raw.casefold())
    without_accents = "".join(
        character for character in decomposed if not unicodedata.combining(character)
    )
    return re.sub(r"[^a-z0-9]+", " ", without_accents).strip()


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


def _match_canonical_genre(normalized: str) -> str | None:
    padded = f" {normalized} "
    for genre, keywords in _PADDED_GENRE_KEYWORDS:
        if any(keyword in padded for keyword in keywords):
            return genre
    return None


def _is_noisy_genre_tag(normalized: str) -> bool:
    padded = f" {normalized} "
    return any(noise in padded for noise in _PADDED_NOISY_GENRE_TAGS)


def normalize_genres(raw_genres: Sequence[str | None] | None) -> list[str]:
    if raw_genres is None:
        return []

    genres: list[str] = []
    seen: set[str] = set()
    has_unmatched_non_noisy = False

    for raw in raw_genres:
        if raw is None:
            continue
        normalized = _normalize_genre_text(raw)
        if not normalized or _is_noisy_genre_tag(normalized):
            continue

        genre = _match_canonical_genre(normalized)
        if genre is None:
            has_unmatched_non_noisy = True
        elif genre not in seen:
            genres.append(genre)
            seen.add(genre)

    if not genres and has_unmatched_non_noisy:
        return ["Other"]
    return genres
