from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from src.core.csv_migration import (
    MAX_AUTHOR_NAME_LENGTH,
    MAX_AUTHORS_COUNT,
    MAX_PUBLISHER_LENGTH,
    build_title_only_key,
)
from src.core.models import (
    BookFormat,
    BookQuote,
    CatalogSource,
    LiteraryForm,
    ReadingSession,
    ReadingStatus,
    ShelfColor,
    UserBook,
)
from src.core.normalizers import (
    build_work_match_key,
    normalize_authors,
    normalize_book_format,
    normalize_date,
    normalize_genres,
    normalize_language,
    normalize_literary_form,
    normalize_publish_date,
    normalize_publisher,
    normalize_title,
    normalize_work_key,
)
from src.core.validators import (
    MAX_NOTES_LENGTH,
    MAX_SHELVES_PER_BOOK,
    MAX_SHELVES_PER_USER,
    slugify_shelf_name,
    validate_book_quote_fields,
    validate_catalog_source,
    validate_cover_url,
    validate_duration_minutes,
    validate_goal_year,
    validate_lent_date,
    validate_lent_to,
    validate_notes,
    validate_optional_isbn,
    validate_page_count,
    validate_rating,
    validate_read_date,
    validate_reading_session_fields,
    validate_reading_status,
    validate_rereads,
    validate_shelf_color,
    validate_shelf_name,
    validate_target_books,
    validate_target_listening_minutes,
    validate_target_pages,
)

MAX_BACKUP_JSON_BYTES: int = 10 * 1024 * 1024
MAX_BACKUP_BOOKS: int = 5_000
MAX_BACKUP_SESSIONS: int = 50_000
MAX_BACKUP_GOALS: int = 200
MAX_BACKUP_SHELVES: int = MAX_SHELVES_PER_USER
MAX_BACKUP_QUOTES: int = 20_000
MAX_TITLE_LENGTH: int = 500
MAX_WORK_ID_LENGTH: int = 256
SUPPORTED_BACKUP_SCHEMA_VERSIONS: frozenset[str] = frozenset({"1.0"})


@dataclass(frozen=True)
class ParsedBackupGoal:
    year: int
    target_books: int | None
    target_pages: int | None
    target_listening_minutes: int | None


@dataclass(frozen=True)
class ParsedBackupShelf:
    name: str
    slug: str
    color: ShelfColor | None


@dataclass(frozen=True)
class ParsedBackupQuote:
    quote_text: str
    page_number: int | None
    chapter: str | None
    note: str | None


@dataclass(frozen=True)
class ParsedBackupSession:
    session_date: str
    pages_read: int | None
    current_page: int | None
    duration_minutes: int | None
    current_chapter: str | None
    notes: str | None


@dataclass(frozen=True)
class ParsedBackupBookEntry:
    entry_index: int
    title: str
    authors: tuple[str, ...]
    isbn: str | None
    status: ReadingStatus
    rating: int | None
    rereads: int
    notes: str | None
    read_date: str | None
    genres: tuple[str, ...] | None
    publish_date: str | None
    work_id: str | None
    cover_url: str | None
    literary_form: LiteraryForm | None
    book_format: BookFormat | None
    page_count: int | None
    duration_minutes: int | None
    language: str | None
    publisher: str | None
    source: CatalogSource
    has_user_override: bool
    sessions: tuple[ParsedBackupSession, ...]
    warnings: tuple[str, ...]
    match_key: str
    lent_to: str | None = None
    lent_date: str | None = None
    shelf_slugs: tuple[str, ...] = ()
    quotes: tuple[ParsedBackupQuote, ...] = ()


@dataclass(frozen=True)
class BackupEntryIssue:
    entry_index: int
    title: str | None
    reason: str


@dataclass(frozen=True)
class ParsedBackupResult:
    schema_version: str
    exported_at: str | None
    total_books: int
    total_sessions: int
    overrides_count: int
    entries: tuple[ParsedBackupBookEntry, ...]
    invalid_entries: tuple[BackupEntryIssue, ...]
    total_goals: int = 0
    goals: tuple[ParsedBackupGoal, ...] = ()
    goal_warnings: tuple[str, ...] = ()
    total_shelves: int = 0
    shelves: tuple[ParsedBackupShelf, ...] = ()
    shelf_warnings: tuple[str, ...] = ()
    total_quotes: int = 0


def quote_dedup_key(
    quote: BookQuote | ParsedBackupQuote,
) -> tuple[str, int | None, str | None, str | None]:
    return (
        quote.quote_text.strip(),
        quote.page_number,
        (quote.chapter or "").strip() or None,
        (quote.note or "").strip() or None,
    )


def session_dedup_key(
    session: ReadingSession | ParsedBackupSession,
) -> tuple[str, int | None, int | None, int | None, str | None, str | None]:
    return (
        session.session_date,
        session.pages_read,
        session.current_page,
        session.duration_minutes,
        (session.current_chapter or "").strip() or None,
        (session.notes or "").strip() or None,
    )


def _clean_optional_str(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.replace("\x00", "").strip()
    return cleaned or None


def _parse_int_field(
    value: object,
    validator: Any,
    warnings: list[str],
    field_label: str,
) -> int | None:
    if value is None:
        return None
    try:
        return validator(value)
    except ValueError as exc:
        warnings.append(f"Ignored invalid {field_label}: {exc}")
        return None


def _parse_entry_sessions(
    raw_sessions: object,
    warnings: list[str],
    *,
    remaining_session_budget: int,
) -> tuple[tuple[ParsedBackupSession, ...], int]:
    if raw_sessions is None:
        return (), 0
    if not isinstance(raw_sessions, list):
        warnings.append("Ignored invalid sessions list (expected an array).")
        return (), 0
    if len(raw_sessions) > remaining_session_budget:
        raise ValueError(f"Backup exceeds the maximum of {MAX_BACKUP_SESSIONS:,} reading sessions.")

    parsed_sessions: list[ParsedBackupSession] = []
    seen_keys: set[tuple[str, int | None, int | None, int | None, str | None, str | None]] = set()
    # export_user_data returns sessions newest-first (session_date DESC, id DESC);
    # reverse so restored rows are inserted chronologically oldest-first.
    for raw_session in reversed(raw_sessions):
        if not isinstance(raw_session, dict):
            warnings.append("Skipped malformed reading session entry.")
            continue
        session_date = raw_session.get("session_date")
        if not isinstance(session_date, str):
            warnings.append("Skipped reading session missing a valid session_date.")
            continue
        try:
            (
                valid_date,
                valid_pages,
                valid_current_page,
                valid_duration,
                valid_chapter,
                valid_notes,
            ) = validate_reading_session_fields(
                session_date=session_date.replace("\x00", ""),
                pages_read=raw_session.get("pages_read"),
                current_page=raw_session.get("current_page"),
                duration_minutes=raw_session.get("duration_minutes"),
                current_chapter=(
                    raw_session["current_chapter"].replace("\x00", "")
                    if isinstance(raw_session.get("current_chapter"), str)
                    else raw_session.get("current_chapter")
                ),
                notes=(
                    raw_session["notes"].replace("\x00", "")
                    if isinstance(raw_session.get("notes"), str)
                    else raw_session.get("notes")
                ),
            )
        except ValueError as exc:
            warnings.append(f"Skipped invalid reading session: {exc}")
            continue

        session = ParsedBackupSession(
            session_date=valid_date,
            pages_read=valid_pages,
            current_page=valid_current_page,
            duration_minutes=valid_duration,
            current_chapter=valid_chapter,
            notes=valid_notes,
        )
        key = session_dedup_key(session)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        parsed_sessions.append(session)

    return tuple(parsed_sessions), len(raw_sessions)


def _parse_entry_quotes(
    raw_quotes: object,
    warnings: list[str],
    *,
    remaining_quote_budget: int,
) -> tuple[tuple[ParsedBackupQuote, ...], int]:
    if raw_quotes is None:
        return (), 0
    if not isinstance(raw_quotes, list):
        warnings.append("Ignored invalid quotes list (expected an array).")
        return (), 0
    if len(raw_quotes) > remaining_quote_budget:
        raise ValueError(f"Backup exceeds the maximum of {MAX_BACKUP_QUOTES:,} book quotes.")

    parsed_quotes: list[ParsedBackupQuote] = []
    seen_keys: set[tuple[str, int | None, str | None, str | None]] = set()
    # Export returns quotes newest-first (id DESC); reverse so restored rows keep original order.
    for raw_quote in reversed(raw_quotes):
        if not isinstance(raw_quote, dict):
            warnings.append("Skipped malformed quote entry.")
            continue
        raw_text = raw_quote.get("quote_text")
        if not isinstance(raw_text, str):
            warnings.append("Skipped quote entry missing quote_text.")
            continue
        try:
            valid_text, valid_page, valid_chapter, valid_note = validate_book_quote_fields(
                quote_text=raw_text.replace("\x00", ""),
                page_number=raw_quote.get("page_number"),
                chapter=(
                    raw_quote["chapter"].replace("\x00", "")
                    if isinstance(raw_quote.get("chapter"), str)
                    else raw_quote.get("chapter")
                ),
                note=(
                    raw_quote["note"].replace("\x00", "")
                    if isinstance(raw_quote.get("note"), str)
                    else raw_quote.get("note")
                ),
            )
        except ValueError as exc:
            warnings.append(f"Skipped invalid quote: {exc}")
            continue
        quote = ParsedBackupQuote(
            quote_text=valid_text,
            page_number=valid_page,
            chapter=valid_chapter,
            note=valid_note,
        )
        key = quote_dedup_key(quote)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        parsed_quotes.append(quote)

    return tuple(parsed_quotes), len(raw_quotes)


def parse_backup_json(json_text: str) -> ParsedBackupResult:
    if not isinstance(json_text, str):
        raise ValueError("Backup JSON payload must be a string.")

    if len(json_text.encode("utf-8")) > MAX_BACKUP_JSON_BYTES:
        raise ValueError(
            f"Backup JSON file exceeds the maximum allowed size of "
            f"{MAX_BACKUP_JSON_BYTES // (1024 * 1024)} MiB."
        )

    cleaned_text = json_text.replace("\x00", "").lstrip().lstrip("\ufeff")
    if not cleaned_text.strip():
        raise ValueError("Backup JSON file is empty.")

    try:
        payload = json.loads(cleaned_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON backup file: {exc.msg}.") from exc

    if not isinstance(payload, dict):
        raise ValueError("Invalid backup JSON: expected a top-level object.")

    schema_version = payload.get("schema_version")
    if (
        not isinstance(schema_version, str)
        or schema_version.strip() not in SUPPORTED_BACKUP_SCHEMA_VERSIONS
    ):
        supported = ", ".join(sorted(SUPPORTED_BACKUP_SCHEMA_VERSIONS))
        raise ValueError(
            f"Unsupported backup schema_version {schema_version!r}. Expected one of: {supported}."
        )
    normalized_schema_version = schema_version.strip()

    raw_books = payload.get("books")
    if not isinstance(raw_books, list):
        raise ValueError("Invalid backup JSON: 'books' must be an array.")
    if len(raw_books) > MAX_BACKUP_BOOKS:
        raise ValueError(f"Backup exceeds the maximum of {MAX_BACKUP_BOOKS:,} books.")

    raw_overrides = payload.get("edition_overrides")
    if raw_overrides is not None:
        if not isinstance(raw_overrides, list):
            raise ValueError("Invalid backup JSON: 'edition_overrides' must be an array.")
        if len(raw_overrides) > MAX_BACKUP_BOOKS:
            raise ValueError(
                f"Backup exceeds the maximum of {MAX_BACKUP_BOOKS:,} edition overrides."
            )

    raw_goals = payload.get("reading_goals")
    parsed_goals: list[ParsedBackupGoal] = []
    goal_warnings: list[str] = []
    if raw_goals is not None:
        if not isinstance(raw_goals, list):
            raise ValueError("Invalid backup JSON: 'reading_goals' must be an array.")
        if len(raw_goals) > MAX_BACKUP_GOALS:
            raise ValueError(f"Backup exceeds the maximum of {MAX_BACKUP_GOALS:,} reading goals.")
        seen_goal_years: set[int] = set()
        for goal_index, raw_goal in enumerate(raw_goals, start=1):
            if not isinstance(raw_goal, dict):
                goal_warnings.append(f"Goal #{goal_index}: Skipped malformed reading goal entry.")
                continue
            try:
                goal_year = validate_goal_year(raw_goal.get("year"))  # type: ignore[arg-type]
                target_books = validate_target_books(raw_goal.get("target_books"))
                target_pages = validate_target_pages(raw_goal.get("target_pages"))
                target_listening_minutes = validate_target_listening_minutes(
                    raw_goal.get("target_listening_minutes")
                )
            except ValueError as exc:
                goal_warnings.append(f"Goal #{goal_index}: Skipped invalid reading goal ({exc}).")
                continue
            if target_books is None and target_pages is None and target_listening_minutes is None:
                goal_warnings.append(
                    f"Goal #{goal_index} ({goal_year}): Skipped empty goal with no targets."
                )
                continue
            if goal_year in seen_goal_years:
                goal_warnings.append(
                    f"Goal #{goal_index} ({goal_year}): Skipped duplicate goal year in backup."
                )
                continue
            seen_goal_years.add(goal_year)
            parsed_goals.append(
                ParsedBackupGoal(
                    year=goal_year,
                    target_books=target_books,
                    target_pages=target_pages,
                    target_listening_minutes=target_listening_minutes,
                )
            )

    raw_shelves = payload.get("shelves")
    shelves_by_slug: dict[str, ParsedBackupShelf] = {}
    shelf_warnings: list[str] = []
    if raw_shelves is not None:
        if not isinstance(raw_shelves, list):
            raise ValueError("Invalid backup JSON: 'shelves' must be an array.")
        if len(raw_shelves) > MAX_BACKUP_SHELVES:
            raise ValueError(
                f"Backup exceeds the maximum of {MAX_BACKUP_SHELVES:,} custom shelves."
            )
        for shelf_index, raw_shelf in enumerate(raw_shelves, start=1):
            if not isinstance(raw_shelf, dict):
                shelf_warnings.append(f"Shelf #{shelf_index}: Skipped malformed shelf entry.")
                continue
            raw_name = raw_shelf.get("name")
            if not isinstance(raw_name, str):
                shelf_warnings.append(f"Shelf #{shelf_index}: Skipped shelf missing name.")
                continue
            try:
                valid_name = validate_shelf_name(raw_name.replace("\x00", ""))
                slug = slugify_shelf_name(valid_name)
            except ValueError as exc:
                shelf_warnings.append(f"Shelf #{shelf_index}: Skipped invalid shelf ({exc}).")
                continue
            color: ShelfColor | None = None
            raw_color = raw_shelf.get("color")
            if raw_color is not None:
                try:
                    color = validate_shelf_color(raw_color)
                except ValueError:
                    shelf_warnings.append(
                        f"Shelf #{shelf_index} ({valid_name}): Ignored invalid color {raw_color!r}."
                    )
            if slug in shelves_by_slug:
                continue
            shelves_by_slug[slug] = ParsedBackupShelf(name=valid_name, slug=slug, color=color)

    exported_at = _clean_optional_str(payload.get("exported_at"))

    entries: list[ParsedBackupBookEntry] = []
    invalid_entries: list[BackupEntryIssue] = []
    seen_raw_sessions = 0
    total_sessions = 0
    seen_raw_quotes = 0
    total_quotes = 0

    for entry_index, item in enumerate(raw_books, start=1):
        if not isinstance(item, dict):
            invalid_entries.append(
                BackupEntryIssue(
                    entry_index=entry_index,
                    title=None,
                    reason="Expected a book entry object.",
                )
            )
            continue

        record = item.get("record")
        if not isinstance(record, dict):
            invalid_entries.append(
                BackupEntryIssue(
                    entry_index=entry_index,
                    title=None,
                    reason="Missing 'record' object.",
                )
            )
            continue

        raw_book = record.get("book")
        if not isinstance(raw_book, dict):
            invalid_entries.append(
                BackupEntryIssue(
                    entry_index=entry_index,
                    title=None,
                    reason="Missing 'record.book' object.",
                )
            )
            continue

        raw_title = raw_book.get("title")
        clean_raw_title = (
            raw_title.replace("\x00", "").strip() if isinstance(raw_title, str) else ""
        )
        if not clean_raw_title:
            invalid_entries.append(
                BackupEntryIssue(
                    entry_index=entry_index,
                    title=None,
                    reason="Missing book title.",
                )
            )
            continue
        if len(clean_raw_title) > MAX_TITLE_LENGTH:
            invalid_entries.append(
                BackupEntryIssue(
                    entry_index=entry_index,
                    title=clean_raw_title[:80],
                    reason=f"Book title exceeds {MAX_TITLE_LENGTH} characters.",
                )
            )
            continue

        warnings: list[str] = []
        title = normalize_title(clean_raw_title)

        raw_authors = raw_book.get("authors")
        if isinstance(raw_authors, list):
            if len(raw_authors) > MAX_AUTHORS_COUNT:
                warnings.append(f"Authors list truncated to {MAX_AUTHORS_COUNT} entries.")
            bounded_authors = [
                author.replace("\x00", "")[:MAX_AUTHOR_NAME_LENGTH]
                for author in raw_authors[:MAX_AUTHORS_COUNT]
                if isinstance(author, str)
            ]
            authors = tuple(normalize_authors(bounded_authors))
        else:
            if raw_authors is not None:
                warnings.append("Ignored invalid authors list.")
            authors = ()

        isbn: str | None = None
        raw_isbn = raw_book.get("isbn")
        if raw_isbn is not None:
            try:
                isbn = validate_optional_isbn(raw_isbn)
            except ValueError:
                warnings.append(f"Invalid ISBN {raw_isbn!r}; restored without ISBN.")
                isbn = None

        status: ReadingStatus = "to_read"
        raw_status = record.get("status")
        if isinstance(raw_status, str):
            try:
                status = validate_reading_status(raw_status)
            except ValueError:
                warnings.append(f"Unknown status {raw_status!r}; defaulted to 'to_read'.")
        elif raw_status is not None:
            warnings.append("Invalid status value; defaulted to 'to_read'.")

        rating = _parse_int_field(record.get("rating"), validate_rating, warnings, "rating")

        rereads = 0
        raw_rereads = record.get("rereads")
        if raw_rereads is not None:
            parsed_rereads = _parse_int_field(raw_rereads, validate_rereads, warnings, "rereads")
            rereads = parsed_rereads if parsed_rereads is not None else 0

        notes: str | None = None
        raw_notes = record.get("notes")
        if isinstance(raw_notes, str):
            stripped_notes = raw_notes.replace("\x00", "").strip()
            if len(stripped_notes) > MAX_NOTES_LENGTH:
                stripped_notes = stripped_notes[:MAX_NOTES_LENGTH].rstrip()
                warnings.append(f"Notes truncated to {MAX_NOTES_LENGTH:,} characters.")
            notes = validate_notes(stripped_notes) if stripped_notes else None
        elif raw_notes is not None:
            warnings.append("Ignored invalid notes value.")

        read_date: str | None = None
        raw_read_date = record.get("read_date")
        if isinstance(raw_read_date, str) and raw_read_date.strip():
            normalized_date = normalize_date(raw_read_date, allow_fuzzy_year=False)
            if normalized_date is None:
                warnings.append(f"Ignored invalid read_date {raw_read_date!r}.")
            else:
                try:
                    read_date = validate_read_date(normalized_date)
                except ValueError:
                    warnings.append(f"Ignored invalid read_date {raw_read_date!r}.")
        elif raw_read_date is not None and raw_read_date != "":
            warnings.append("Ignored invalid read_date value.")

        genres: tuple[str, ...] | None = None
        raw_genres = raw_book.get("genres")
        if isinstance(raw_genres, list):
            normalized_genres = normalize_genres(
                [item.replace("\x00", "") for item in raw_genres if isinstance(item, str)],
                preserve_explicit_broad=True,
            )
            genres = tuple(normalized_genres) if normalized_genres else None
        elif raw_genres is not None:
            warnings.append("Ignored invalid genres list.")

        publish_date = normalize_publish_date(_clean_optional_str(raw_book.get("publish_date")))
        raw_work_id = _clean_optional_str(raw_book.get("work_id"))
        if raw_work_id and len(raw_work_id) > MAX_WORK_ID_LENGTH:
            warnings.append(f"Ignored oversized work_id (>{MAX_WORK_ID_LENGTH} characters).")
            work_id = None
        else:
            work_id = normalize_work_key(raw_work_id)

        cover_url: str | None = None
        raw_cover_url = raw_book.get("cover_url")
        if isinstance(raw_cover_url, str) and raw_cover_url.strip():
            try:
                cover_url = validate_cover_url(raw_cover_url)
            except ValueError:
                warnings.append("Ignored invalid cover_url.")
        elif raw_cover_url is not None and raw_cover_url != "":
            warnings.append("Ignored invalid cover_url value.")

        literary_form = normalize_literary_form(_clean_optional_str(raw_book.get("literary_form")))
        book_format = normalize_book_format(_clean_optional_str(raw_book.get("format")))
        page_count = _parse_int_field(
            raw_book.get("page_count"), validate_page_count, warnings, "page_count"
        )
        duration_minutes = _parse_int_field(
            raw_book.get("duration_minutes"),
            validate_duration_minutes,
            warnings,
            "duration_minutes",
        )
        language = normalize_language(_clean_optional_str(raw_book.get("language")))
        raw_publisher = _clean_optional_str(raw_book.get("publisher"))
        if raw_publisher and len(raw_publisher) > MAX_PUBLISHER_LENGTH:
            raw_publisher = raw_publisher[:MAX_PUBLISHER_LENGTH].rstrip()
            warnings.append(f"Publisher truncated to {MAX_PUBLISHER_LENGTH} characters.")
        publisher = normalize_publisher(raw_publisher)

        source: CatalogSource = "manual"
        raw_source = raw_book.get("source")
        if isinstance(raw_source, str):
            try:
                source = validate_catalog_source(raw_source)
            except ValueError:
                source = "manual"

        has_user_override = record.get("has_user_override") is True

        lent_to: str | None = None
        raw_lent_to = record.get("lent_to")
        if isinstance(raw_lent_to, str) and raw_lent_to.strip():
            try:
                lent_to = validate_lent_to(raw_lent_to.replace("\x00", ""))
            except ValueError as exc:
                warnings.append(f"Ignored invalid lent_to: {exc}")
        elif raw_lent_to is not None and raw_lent_to != "":
            warnings.append("Ignored invalid lent_to value.")

        lent_date: str | None = None
        raw_lent_date = record.get("lent_date")
        if lent_to is not None and isinstance(raw_lent_date, str) and raw_lent_date.strip():
            try:
                lent_date = validate_lent_date(raw_lent_date.replace("\x00", ""))
            except ValueError:
                warnings.append(f"Ignored invalid lent_date {raw_lent_date!r}.")
        elif raw_lent_date is not None and raw_lent_date != "" and lent_to is not None:
            warnings.append("Ignored invalid lent_date value.")

        entry_shelf_slugs: list[str] = []
        raw_entry_shelves = record.get("shelves")
        if isinstance(raw_entry_shelves, list):
            seen_entry_slugs: set[str] = set()
            for raw_item in raw_entry_shelves[:MAX_SHELVES_PER_BOOK]:
                shelf_name_raw: object = (
                    raw_item.get("name") if isinstance(raw_item, dict) else raw_item
                )
                shelf_color_raw: object = (
                    raw_item.get("color") if isinstance(raw_item, dict) else None
                )
                if not isinstance(shelf_name_raw, str):
                    continue
                try:
                    valid_name = validate_shelf_name(shelf_name_raw.replace("\x00", ""))
                    slug = slugify_shelf_name(valid_name)
                except ValueError:
                    continue
                if slug not in shelves_by_slug and len(shelves_by_slug) < MAX_BACKUP_SHELVES:
                    color_val: ShelfColor | None = None
                    if isinstance(shelf_color_raw, str):
                        try:
                            color_val = validate_shelf_color(shelf_color_raw)
                        except ValueError:
                            color_val = None
                    shelves_by_slug[slug] = ParsedBackupShelf(
                        name=valid_name,
                        slug=slug,
                        color=color_val,
                    )
                if slug in shelves_by_slug and slug not in seen_entry_slugs:
                    seen_entry_slugs.add(slug)
                    entry_shelf_slugs.append(slug)
        elif raw_entry_shelves is not None:
            warnings.append("Ignored invalid record shelves list.")

        sessions, raw_session_count = _parse_entry_sessions(
            item.get("sessions"),
            warnings,
            remaining_session_budget=MAX_BACKUP_SESSIONS - seen_raw_sessions,
        )
        seen_raw_sessions += raw_session_count
        total_sessions += len(sessions)

        quotes, raw_quote_count = _parse_entry_quotes(
            item.get("quotes"),
            warnings,
            remaining_quote_budget=MAX_BACKUP_QUOTES - seen_raw_quotes,
        )
        seen_raw_quotes += raw_quote_count
        total_quotes += len(quotes)

        entries.append(
            ParsedBackupBookEntry(
                entry_index=entry_index,
                title=title,
                authors=authors,
                isbn=isbn,
                status=status,
                rating=rating,
                rereads=rereads,
                notes=notes,
                read_date=read_date,
                genres=genres,
                publish_date=publish_date,
                work_id=work_id,
                cover_url=cover_url,
                literary_form=literary_form,
                book_format=book_format,
                page_count=page_count,
                duration_minutes=duration_minutes,
                language=language,
                publisher=publisher,
                source=source,
                has_user_override=has_user_override,
                sessions=sessions,
                warnings=tuple(warnings),
                match_key=build_work_match_key(title, authors),
                lent_to=lent_to,
                lent_date=lent_date,
                shelf_slugs=tuple(entry_shelf_slugs),
                quotes=quotes,
            )
        )

    return ParsedBackupResult(
        schema_version=normalized_schema_version,
        exported_at=exported_at,
        total_books=len(raw_books),
        total_sessions=total_sessions,
        overrides_count=sum(1 for entry in entries if entry.has_user_override),
        entries=tuple(entries),
        invalid_entries=tuple(invalid_entries),
        total_goals=len(parsed_goals),
        goals=tuple(parsed_goals),
        goal_warnings=tuple(goal_warnings),
        total_shelves=len(shelves_by_slug),
        shelves=tuple(shelves_by_slug.values()),
        shelf_warnings=tuple(shelf_warnings),
        total_quotes=total_quotes,
    )


def match_existing_backup_entry(
    entry: ParsedBackupBookEntry,
    by_isbn: Mapping[str, UserBook],
    by_match_key: Mapping[str, UserBook],
) -> UserBook | None:
    if entry.isbn:
        if entry.isbn in by_isbn:
            return by_isbn[entry.isbn]
        # Never collide two distinct ISBN editions of the same work via match_key;
        # only fall back when the existing tracked record has no ISBN (e.g. Cloud Mode).
        if entry.match_key:
            candidate = by_match_key.get(entry.match_key)
            if candidate is not None and candidate.book.isbn is None:
                return candidate
        return None
    if entry.match_key:
        return by_match_key.get(entry.match_key)
    if not entry.authors:
        title_key = build_title_only_key(entry.title)
        if title_key:
            candidate = by_match_key.get(title_key)
            if candidate is not None and candidate.book.isbn is None and not candidate.book.authors:
                return candidate
    return None
