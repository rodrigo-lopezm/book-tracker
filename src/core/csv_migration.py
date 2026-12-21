from __future__ import annotations

import csv
import html
import io
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from src.core.models import BookFormat, LiteraryForm, ReadingStatus, UserBook
from src.core.normalizers import (
    build_work_match_key,
    normalize_authors,
    normalize_book_format,
    normalize_genres,
    normalize_language,
    normalize_literary_form,
    normalize_publish_date,
    normalize_publisher,
    normalize_title,
)
from src.core.utils import clean_isbn, to_isbn13, validate_isbn
from src.core.validators import (
    MAX_NOTES_LENGTH,
    MAX_REREADS,
    validate_cover_url,
    validate_duration_minutes,
    validate_page_count,
    validate_read_date,
)

MAX_CSV_BYTES: int = 5 * 1024 * 1024
MAX_CSV_ROWS: int = 5_000
MAX_ENRICH_BATCH: int = 25

CsvSourceFormat = Literal["goodreads", "storygraph", "leafline", "generic"]

EXPORT_CSV_HEADERS: tuple[str, ...] = (
    "Title",
    "Author",
    "Additional Authors",
    "ISBN",
    "ISBN13",
    "My Rating",
    "Publisher",
    "Binding",
    "Number of Pages",
    "Year Published",
    "Date Read",
    "Exclusive Shelf",
    "My Review",
    "Read Count",
    "Leafline Format",
    "Leafline Language",
    "Leafline Genres",
    "Leafline Literary Form",
    "Leafline Duration Minutes",
    "Leafline Rating 10",
    "Leafline Rereads",
    "Leafline Cover URL",
)

_EXCEL_FORMULA_RE = re.compile(r'^\s*=\s*"(.*)"\s*$', re.DOTALL)
_BR_TAG_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_SIMPLE_HTML_TAG_RE = re.compile(r"</?[a-zA-Z][a-zA-Z0-9]*(?:\s[^<>]*)?/?>")
_DATE_TOKEN_RE = re.compile(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{4}[-/.]\d{1,2}|\d{4}")
_DANGEROUS_CSV_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")
_FORMULA_TRIGGER_CHARS = ("=", "+", "-", "@")
MAX_TITLE_LENGTH = 500
MAX_PUBLISHER_LENGTH = 300
MAX_AUTHORS_COUNT = 50
MAX_AUTHOR_NAME_LENGTH = 200
_TITLE_ONLY_PREFIX = "title_only:"

_STATUS_MAP: dict[str, ReadingStatus] = {
    "read": "completed",
    "completed": "completed",
    "finished": "completed",
    "currently-reading": "reading",
    "currently reading": "reading",
    "reading": "reading",
    "to-read": "to_read",
    "to read": "to_read",
    "want to read": "to_read",
    "to_read": "to_read",
    "up next": "to_read",
    "did-not-finish": "abandoned",
    "did not finish": "abandoned",
    "dnf": "abandoned",
    "abandoned": "abandoned",
}

_STATUS_TO_GOODREADS_SHELF: dict[ReadingStatus, str] = {
    "completed": "read",
    "reading": "currently-reading",
    "to_read": "to-read",
    "abandoned": "did-not-finish",
}

_GOODREADS_HEADERS = frozenset(
    {
        "exclusive shelf",
        "author l-f",
        "bookshelves",
        "book id",
        "my review",
        "additional authors",
    }
)
_STORYGRAPH_HEADERS = frozenset(
    {
        "isbn/uid",
        "read status",
        "last date read",
        "dates read",
    }
)


@dataclass(frozen=True)
class ParsedCsvBookRow:
    row_number: int
    title: str
    authors: tuple[str, ...]
    isbn: str | None
    raw_isbn: str | None
    status: ReadingStatus
    rating: int | None
    rereads: int
    read_date: str | None
    notes: str | None
    publisher: str | None
    publish_date: str | None
    book_format: BookFormat | None
    page_count: int | None
    duration_minutes: int | None
    language: str | None
    literary_form: LiteraryForm | None
    genres: tuple[str, ...] | None
    cover_url: str | None
    warnings: tuple[str, ...]
    match_key: str


@dataclass(frozen=True)
class CsvRowIssue:
    row_number: int
    title: str | None
    reason: str


@dataclass(frozen=True)
class ParsedCsvResult:
    detected_format: CsvSourceFormat
    total_rows: int
    rows: tuple[ParsedCsvBookRow, ...]
    invalid_rows: tuple[CsvRowIssue, ...]
    ignored_custom_shelves_count: int


def _detect_format(headers: set[str]) -> CsvSourceFormat:
    if any(header.startswith("leafline ") for header in headers):
        return "leafline"
    if (headers & _STORYGRAPH_HEADERS) or ("star rating" in headers and "authors" in headers):
        return "storygraph"
    if (headers & _GOODREADS_HEADERS) or ("my rating" in headers and "isbn13" in headers):
        return "goodreads"
    return "generic"


def _get_cell(row: Sequence[str], header_index: Mapping[str, int], key: str) -> str:
    idx = header_index.get(key)
    if idx is None or idx >= len(row):
        return ""
    return row[idx].strip()


def _first_non_empty(
    row: Sequence[str],
    header_index: Mapping[str, int],
    keys: Sequence[str],
) -> str:
    for key in keys:
        value = _get_cell(row, header_index, key)
        if value:
            return value
    return ""


def _unwrap_excel_isbn(raw: str) -> str:
    cleaned = raw.strip()
    match = _EXCEL_FORMULA_RE.match(cleaned)
    if match:
        cleaned = match.group(1).strip()
    if len(cleaned) >= 2 and cleaned[0] == '"' and cleaned[-1] == '"':
        cleaned = cleaned[1:-1].strip()
    return cleaned


def _parse_isbn(
    row: Sequence[str],
    header_index: Mapping[str, int],
    warnings: list[str],
) -> tuple[str | None, str | None]:
    candidates: list[str] = []
    for key in ("isbn13", "isbn-13", "isbn 13", "isbn", "isbn/uid"):
        raw = _get_cell(row, header_index, key)
        if not raw:
            continue
        unwrapped = _unwrap_excel_isbn(raw)
        if unwrapped:
            candidates.append(unwrapped)

    if not candidates:
        return None, None

    for candidate in candidates:
        if validate_isbn(candidate):
            return to_isbn13(candidate), candidate

    first_invalid = candidates[0]
    warnings.append(f"Invalid or unsupported ISBN/UID '{first_invalid}'; imported without ISBN.")
    return None, first_invalid


def _parse_authors(row: Sequence[str], header_index: Mapping[str, int]) -> tuple[str, ...]:
    raw_authors: list[str | None] = []

    single_author = _get_cell(row, header_index, "author")
    if single_author:
        raw_authors.extend(part.strip() for part in single_author.split(";") if part.strip())

    multi_authors = _get_cell(row, header_index, "authors")
    if multi_authors:
        raw_authors.extend(
            part.strip() for part in re.split(r"[;,]", multi_authors) if part.strip()
        )

    additional = _get_cell(row, header_index, "additional authors")
    if additional:
        raw_authors.extend(part.strip() for part in re.split(r"[;,]", additional) if part.strip())

    bounded = [
        author[:MAX_AUTHOR_NAME_LENGTH]
        for author in raw_authors[:MAX_AUTHORS_COUNT]
        if isinstance(author, str) and author
    ]
    return tuple(normalize_authors(bounded))


def _parse_int(raw: str) -> int | None:
    try:
        return int(raw.strip())
    except ValueError:
        return None


def _parse_read_date(
    row: Sequence[str],
    header_index: Mapping[str, int],
    warnings: list[str],
) -> str | None:
    raw_date = _first_non_empty(row, header_index, ("date read", "last date read", "read date"))
    if raw_date:
        try:
            return validate_read_date(raw_date)
        except ValueError:
            warnings.append(f"Unparseable read date '{raw_date}'; ignored.")
            return None

    dates_read = _get_cell(row, header_index, "dates read")
    if not dates_read:
        return None

    chunks = [chunk.strip() for chunk in dates_read.split(",") if chunk.strip()]
    if not chunks:
        return None
    last_chunk = chunks[-1]
    if last_chunk.rstrip().endswith("-"):
        # StoryGraph open-ended reading interval (e.g., "2024/01/01-"): started but not finished.
        return None
    tokens = _DATE_TOKEN_RE.findall(last_chunk)
    candidate = tokens[-1] if tokens else last_chunk
    try:
        return validate_read_date(candidate)
    except ValueError:
        warnings.append(f"Unparseable read date '{dates_read[:80]}'; ignored.")
        return None


def _parse_read_count(
    row: Sequence[str],
    header_index: Mapping[str, int],
    warnings: list[str],
) -> int | None:
    raw_count = _get_cell(row, header_index, "read count")
    if not raw_count:
        return None
    parsed = _parse_int(raw_count)
    if parsed is None or parsed < 0:
        warnings.append(f"Invalid read count '{raw_count}'; ignored.")
        return None
    return parsed


def _parse_status_and_shelves(
    row: Sequence[str],
    header_index: Mapping[str, int],
    *,
    read_date: str | None,
    read_count: int | None,
    warnings: list[str],
) -> tuple[ReadingStatus, int]:
    ignored_shelves = 0
    raw_status = _first_non_empty(
        row,
        header_index,
        ("exclusive shelf", "read status", "status", "shelf"),
    )

    if raw_status:
        normalized_key = " ".join(raw_status.lower().split())
        mapped = _STATUS_MAP.get(normalized_key)
        if mapped is not None:
            status: ReadingStatus = mapped
        else:
            ignored_shelves += 1
            status = "completed" if (read_date is not None or (read_count or 0) >= 1) else "to_read"
            warnings.append(f"Unknown shelf '{raw_status}'; mapped to '{status}'.")
    else:
        status = "completed" if (read_date is not None or (read_count or 0) >= 1) else "to_read"

    for extra_col in ("bookshelves", "tags"):
        raw_extra = _get_cell(row, header_index, extra_col)
        if not raw_extra:
            continue
        for token in re.split(r"[,;]", raw_extra):
            cleaned_token = " ".join(token.lower().split())
            if cleaned_token and cleaned_token not in _STATUS_MAP:
                ignored_shelves += 1

    return status, ignored_shelves


def _parse_rating(
    row: Sequence[str],
    header_index: Mapping[str, int],
    warnings: list[str],
) -> int | None:
    raw_leafline = _get_cell(row, header_index, "leafline rating 10")
    if raw_leafline:
        parsed_leafline = _parse_int(raw_leafline)
        if parsed_leafline is not None and 0 <= parsed_leafline <= 10:
            return parsed_leafline
        warnings.append(f"Invalid Leafline rating '{raw_leafline}'; expected integer 0-10.")

    raw_star = _first_non_empty(row, header_index, ("my rating", "star rating", "rating"))
    if not raw_star:
        return None
    try:
        star_value = float(raw_star)
    except ValueError:
        warnings.append(f"Invalid rating '{raw_star}'; ignored.")
        return None
    if not math.isfinite(star_value):
        warnings.append(f"Invalid rating '{raw_star}'; ignored.")
        return None
    if star_value == 0:
        return None
    if not (0 < star_value <= 5):
        warnings.append(f"Out-of-range star rating '{raw_star}'; ignored.")
        return None

    doubled = star_value * 2
    rounded = max(1, min(10, round(doubled)))
    if abs(doubled - round(doubled)) > 1e-6:
        warnings.append(f"Rounded star rating {raw_star} to {rounded / 2:g} stars ({rounded}/10).")
    return rounded


def _parse_rereads(
    row: Sequence[str],
    header_index: Mapping[str, int],
    *,
    status: ReadingStatus,
    read_count: int | None,
    warnings: list[str],
) -> int:
    raw_leafline_rereads = _get_cell(row, header_index, "leafline rereads")
    if raw_leafline_rereads:
        parsed = _parse_int(raw_leafline_rereads)
        if parsed is not None:
            clamped = max(0, min(MAX_REREADS, parsed))
            if clamped != parsed:
                warnings.append(f"Clamped Leafline rereads '{raw_leafline_rereads}' to {clamped}.")
            return clamped
        warnings.append(f"Invalid Leafline rereads '{raw_leafline_rereads}'; ignored.")

    if read_count is None:
        return 0
    raw_rereads = (
        max(0, read_count - 1)
        if (status == "completed" and read_count >= 1)
        else max(0, read_count)
    )
    clamped = min(MAX_REREADS, raw_rereads)
    if clamped != raw_rereads:
        warnings.append(f"Clamped reread count {raw_rereads} to {MAX_REREADS}.")
    return clamped


def _clean_notes(raw: str, warnings: list[str]) -> str | None:
    if not raw:
        return None
    text = _BR_TAG_RE.sub("\n", raw)
    text = _SIMPLE_HTML_TAG_RE.sub("", text)
    text = html.unescape(text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        return None
    if len(text) > MAX_NOTES_LENGTH:
        warnings.append(f"Review/notes truncated to {MAX_NOTES_LENGTH:,} characters.")
        text = text[:MAX_NOTES_LENGTH].rstrip()
    return text or None


def _parse_book_format(row: Sequence[str], header_index: Mapping[str, int]) -> BookFormat | None:
    raw_format = _first_non_empty(row, header_index, ("leafline format", "format", "binding"))
    if not raw_format:
        return None
    if raw_format.strip().lower() == "audio":
        raw_format = "audiobook"
    return normalize_book_format(raw_format)


def _parse_positive_bound(
    raw: str,
    validator_fn,
    *,
    label: str,
    warnings: list[str],
) -> int | None:
    if not raw:
        return None
    parsed = _parse_int(raw)
    if parsed is None:
        warnings.append(f"Invalid {label} '{raw}'; ignored.")
        return None
    if parsed == 0:
        return None
    try:
        return validator_fn(parsed)
    except ValueError:
        warnings.append(f"Out-of-range {label} '{raw}'; ignored.")
        return None


def _parse_genres(row: Sequence[str], header_index: Mapping[str, int]) -> tuple[str, ...] | None:
    raw_genres = _first_non_empty(row, header_index, ("leafline genres", "genres"))
    if not raw_genres:
        return None
    parts = [part.strip() for part in re.split(r"[,;|]", raw_genres) if part.strip()]
    normalized = normalize_genres(parts, preserve_explicit_broad=True)
    return tuple(normalized) if normalized else None


def _parse_cover_url(
    row: Sequence[str],
    header_index: Mapping[str, int],
    warnings: list[str],
) -> str | None:
    raw_url = _first_non_empty(row, header_index, ("leafline cover url", "cover url"))
    if not raw_url:
        return None
    try:
        return validate_cover_url(raw_url)
    except ValueError:
        warnings.append("Invalid cover URL dropped.")
        return None


def parse_books_csv(csv_text: str) -> ParsedCsvResult:
    if not isinstance(csv_text, str):
        raise ValueError("CSV content must be a string.")
    if len(csv_text.encode("utf-8")) > MAX_CSV_BYTES:
        raise ValueError(f"CSV file exceeds maximum size of {MAX_CSV_BYTES:,} bytes.")

    cleaned_text = csv_text[1:] if csv_text.startswith("\ufeff") else csv_text
    cleaned_text = cleaned_text.replace("\x00", "")
    if not cleaned_text.strip():
        raise ValueError("CSV file is empty.")

    try:
        reader = csv.reader(io.StringIO(cleaned_text, newline=""))
        raw_header = next(reader, None)
    except csv.Error as exc:
        raise ValueError(f"Malformed CSV header: {exc}") from exc

    if not raw_header:
        raise ValueError("CSV file is missing a header row.")

    header_index: dict[str, int] = {}
    for index, column in enumerate(raw_header):
        key = column.strip().lstrip("\ufeff").lower()
        if key and key not in header_index:
            header_index[key] = index

    if not header_index:
        raise ValueError("CSV file is missing a header row.")
    if "title" not in header_index:
        raise ValueError("CSV file must include a 'Title' column.")

    detected_format = _detect_format(set(header_index))
    parsed_rows: list[ParsedCsvBookRow] = []
    invalid_rows: list[CsvRowIssue] = []
    total_rows = 0
    ignored_custom_shelves_count = 0

    try:
        for row_number, values in enumerate(reader, start=2):
            if not any(cell.strip() for cell in values):
                continue

            total_rows += 1
            if total_rows > MAX_CSV_ROWS:
                raise ValueError(f"CSV file exceeds maximum row limit of {MAX_CSV_ROWS:,} rows.")

            raw_title = _get_cell(values, header_index, "title")
            if not raw_title:
                invalid_rows.append(
                    CsvRowIssue(row_number=row_number, title=None, reason="Missing title.")
                )
                continue
            if len(raw_title) > MAX_TITLE_LENGTH:
                invalid_rows.append(
                    CsvRowIssue(
                        row_number=row_number,
                        title=raw_title[:80],
                        reason=f"Title exceeds {MAX_TITLE_LENGTH} characters.",
                    )
                )
                continue

            title = normalize_title(raw_title)
            warnings: list[str] = []

            authors = _parse_authors(values, header_index)
            isbn, raw_isbn = _parse_isbn(values, header_index, warnings)
            read_date = _parse_read_date(values, header_index, warnings)
            read_count = _parse_read_count(values, header_index, warnings)
            status, row_ignored_shelves = _parse_status_and_shelves(
                values,
                header_index,
                read_date=read_date,
                read_count=read_count,
                warnings=warnings,
            )
            ignored_custom_shelves_count += row_ignored_shelves

            rating = _parse_rating(values, header_index, warnings)
            rereads = _parse_rereads(
                values,
                header_index,
                status=status,
                read_count=read_count,
                warnings=warnings,
            )
            raw_notes = _first_non_empty(
                values,
                header_index,
                ("my review", "review", "notes", "private notes"),
            )
            notes = _clean_notes(raw_notes, warnings)
            raw_publisher = _first_non_empty(values, header_index, ("publisher",))
            if raw_publisher and len(raw_publisher) > MAX_PUBLISHER_LENGTH:
                raw_publisher = raw_publisher[:MAX_PUBLISHER_LENGTH].rstrip()
                warnings.append(f"Publisher truncated to {MAX_PUBLISHER_LENGTH} characters.")
            publisher = normalize_publisher(raw_publisher)
            publish_date = normalize_publish_date(
                _first_non_empty(
                    values,
                    header_index,
                    ("year published", "original publication year", "publish date"),
                )
            )
            book_format = _parse_book_format(values, header_index)
            page_count = _parse_positive_bound(
                _first_non_empty(values, header_index, ("number of pages", "page count", "pages")),
                validate_page_count,
                label="page count",
                warnings=warnings,
            )
            duration_minutes = _parse_positive_bound(
                _first_non_empty(
                    values,
                    header_index,
                    ("leafline duration minutes", "duration minutes", "duration"),
                ),
                validate_duration_minutes,
                label="duration minutes",
                warnings=warnings,
            )
            language = normalize_language(
                _first_non_empty(values, header_index, ("leafline language", "language"))
            )
            literary_form = normalize_literary_form(
                _first_non_empty(values, header_index, ("leafline literary form", "literary form"))
            )
            genres = _parse_genres(values, header_index)
            cover_url = _parse_cover_url(values, header_index, warnings)
            match_key = build_work_match_key(title, authors)

            parsed_rows.append(
                ParsedCsvBookRow(
                    row_number=row_number,
                    title=title,
                    authors=authors,
                    isbn=isbn,
                    raw_isbn=raw_isbn,
                    status=status,
                    rating=rating,
                    rereads=rereads,
                    read_date=read_date,
                    notes=notes,
                    publisher=publisher,
                    publish_date=publish_date,
                    book_format=book_format,
                    page_count=page_count,
                    duration_minutes=duration_minutes,
                    language=language,
                    literary_form=literary_form,
                    genres=genres,
                    cover_url=cover_url,
                    warnings=tuple(warnings),
                    match_key=match_key,
                )
            )
    except csv.Error as exc:
        raise ValueError(f"Malformed CSV content: {exc}") from exc

    return ParsedCsvResult(
        detected_format=detected_format,
        total_rows=total_rows,
        rows=tuple(parsed_rows),
        invalid_rows=tuple(invalid_rows),
        ignored_custom_shelves_count=ignored_custom_shelves_count,
    )


def build_title_only_key(title: str | None) -> str:
    clean_title = normalize_title(title)
    if clean_title == "Unknown title":
        return ""
    normalized = re.sub(r"[^a-z0-9]+", " ", clean_title.casefold()).strip()
    return f"{_TITLE_ONLY_PREFIX}{normalized}" if normalized else ""


def build_existing_lookup(
    records: Sequence[UserBook],
) -> tuple[dict[str, UserBook], dict[str, UserBook]]:
    by_isbn: dict[str, UserBook] = {}
    by_match_key: dict[str, UserBook] = {}
    for record in records:
        if record.book.isbn:
            isbn_key = (
                to_isbn13(record.book.isbn)
                if validate_isbn(record.book.isbn)
                else clean_isbn(record.book.isbn)
            )
            if isbn_key and isbn_key not in by_isbn:
                by_isbn[isbn_key] = record
        match_key = build_work_match_key(record.book.title, record.book.authors)
        if match_key:
            # Prefer indexing ISBN-less records under match_key so fallback matching
            # finds private manual books even when another ISBN edition exists.
            if record.book.isbn is None:
                by_match_key[match_key] = record
            else:
                by_match_key.setdefault(match_key, record)
        elif record.book.isbn is None and not record.book.authors:
            title_key = build_title_only_key(record.book.title)
            if title_key and title_key not in by_match_key:
                by_match_key[title_key] = record
    return by_isbn, by_match_key


def match_existing_record(
    row: ParsedCsvBookRow,
    by_isbn: Mapping[str, UserBook],
    by_match_key: Mapping[str, UserBook],
) -> UserBook | None:
    if row.isbn:
        isbn_key = to_isbn13(row.isbn) if validate_isbn(row.isbn) else clean_isbn(row.isbn)
        if isbn_key and isbn_key in by_isbn:
            return by_isbn[isbn_key]
        # Never collide two distinct ISBN editions of the same work via match_key;
        # only fall back when the existing tracked record has no ISBN (e.g. Cloud Mode).
        if row.match_key:
            candidate = by_match_key.get(row.match_key)
            if candidate is not None and candidate.book.isbn is None:
                return candidate
        return None
    if row.match_key:
        return by_match_key.get(row.match_key)
    if not row.authors:
        title_key = build_title_only_key(row.title)
        if title_key:
            candidate = by_match_key.get(title_key)
            if candidate is not None and candidate.book.isbn is None and not candidate.book.authors:
                return candidate
    return None


def sanitize_csv_cell(value: str) -> str:
    if not value:
        return value
    if value[0] in _DANGEROUS_CSV_PREFIXES or value.lstrip(" \t\r\n").startswith(
        _FORMULA_TRIGGER_CHARS
    ):
        return f"'{value}"
    return value


def _format_export_isbns(raw_isbn: str | None) -> tuple[str, str]:
    if not raw_isbn:
        return "", ""
    cleaned = clean_isbn(raw_isbn)
    if not cleaned:
        return "", ""
    if validate_isbn(cleaned):
        if len(cleaned) == 10:
            return sanitize_csv_cell(cleaned), sanitize_csv_cell(to_isbn13(cleaned))
        return "", sanitize_csv_cell(cleaned)
    return sanitize_csv_cell(cleaned), ""


def export_books_to_csv(records: Sequence[UserBook]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(EXPORT_CSV_HEADERS)

    for record in records:
        book = record.book
        authors = [a.strip() for a in book.authors if isinstance(a, str) and a.strip()]
        primary_author = sanitize_csv_cell(authors[0]) if authors else ""
        additional_authors = sanitize_csv_cell(", ".join(authors[1:])) if len(authors) > 1 else ""
        isbn10, isbn13 = _format_export_isbns(book.isbn)

        if record.rating is None or record.rating == 0:
            my_rating = "0"
        else:
            my_rating = f"{record.rating / 2:g}"

        safe_rereads = max(0, record.rereads)
        read_count = 1 + safe_rereads if record.status == "completed" else safe_rereads
        binding = book.format.title() if book.format else ""
        genres_text = ", ".join(book.genres) if book.genres else ""

        writer.writerow(
            (
                sanitize_csv_cell(book.title),
                primary_author,
                additional_authors,
                isbn10,
                isbn13,
                my_rating,
                sanitize_csv_cell(book.publisher or ""),
                sanitize_csv_cell(binding),
                str(book.page_count) if book.page_count is not None else "",
                sanitize_csv_cell(book.publish_date or ""),
                sanitize_csv_cell(record.read_date or ""),
                _STATUS_TO_GOODREADS_SHELF.get(record.status, "to-read"),
                sanitize_csv_cell(record.notes or ""),
                str(read_count),
                sanitize_csv_cell(book.format or ""),
                sanitize_csv_cell(book.language or ""),
                sanitize_csv_cell(genres_text),
                sanitize_csv_cell(book.literary_form or ""),
                str(book.duration_minutes) if book.duration_minutes is not None else "",
                str(record.rating) if record.rating is not None else "",
                str(safe_rereads),
                sanitize_csv_cell(book.cover_url or ""),
            )
        )

    return buffer.getvalue()
