import logging
import re
from contextlib import ExitStack
from dataclasses import dataclass

from dotenv import load_dotenv

from src.core.errors import ConfigurationError, ProviderUnavailableError
from src.core.interfaces import BookProvider, BookRepository
from src.core.models import Book, ReadingStatus, UserBook
from src.core.normalizers import normalize_book
from src.core.providers import FallbackBookProvider
from src.core.utils import validate_isbn
from src.core.validators import (
    VALID_READING_STATUSES,
    validate_notes,
    validate_rating,
    validate_read_date,
    validate_reading_status,
    validate_rereads,
)
from src.infrastructure.database import CachedBookProvider
from src.infrastructure.factory import create_repository, resolve_database_url_from_env
from src.infrastructure.google_books import GoogleBooksClient
from src.infrastructure.open_library import OpenLibraryClient

load_dotenv()

DEFAULT_USER_ID = "local"


@dataclass
class ReadingRecordInput:
    status: ReadingStatus
    rating: int | None
    rereads: int
    notes: str | None
    read_date: str | None


def format_book(book: Book) -> str:
    authors = ", ".join(author for author in book.authors if author) or "Unknown"
    title = book.title or "Unknown"
    publish_date = book.publish_date or "Unknown"
    genres = ", ".join(genre for genre in (book.genres or []) if genre) or "Unknown"
    lines = [
        f"Title: {title}",
        f"Author(s): {authors}",
        f"Publish date: {publish_date}",
        f"Genre(s): {genres}",
    ]
    if book.literary_form:
        lines.append(f"Literary form: {book.literary_form}")
    if book.format:
        lines.append(f"Format: {book.format}")
    if book.page_count is not None:
        lines.append(f"Pages: {book.page_count}")
    if book.duration_minutes is not None:
        lines.append(f"Duration: {book.duration_minutes} min")
    if book.language:
        lines.append(f"Language: {book.language}")
    if book.publisher:
        lines.append(f"Publisher: {book.publisher}")
    return "\n".join(lines)


def format_rating(rating: int | None) -> str:
    if rating is None:
        return "Unrated"
    if rating % 2 == 0:
        return f"{rating // 2}/5"
    return f"{rating / 2:.1f}/5"


def format_user_book(record: UserBook) -> str:
    rating = format_rating(record.rating)
    read_date = record.read_date or "Unknown"
    notes = record.notes or "None"
    return (
        f"{format_book(record.book)}\n"
        f"Status: {record.status} | Rating: {rating} | "
        f"Rereads: {record.rereads} | Read date: {read_date}\n"
        f"Notes: {notes}"
    )


def prompt_manual_book(isbn: str) -> Book | None:
    confirm = input("Add manually? [y/N]: ").strip().lower()
    if confirm not in {"y", "yes"}:
        return None

    raw_title = input("Title (blank to cancel): ").strip()
    if not raw_title:
        print("Manual entry canceled.")
        return None

    raw_authors = input("Author(s) (separate multiple with ';', optional): ").strip()
    authors = [part for part in raw_authors.split(";") if part.strip()] if raw_authors else []

    raw_publish_date = input("Publish date (optional): ").strip() or None

    raw_genres = input("Genre(s) (separate multiple with ',', optional): ").strip()
    genres = [part for part in re.split(r"[,;]", raw_genres) if part.strip()] if raw_genres else []

    return normalize_book(
        Book(
            isbn=isbn,
            title=raw_title,
            authors=authors,
            genres=genres,
            publish_date=raw_publish_date,
        )
    )


def prompt_user_book(existing: UserBook | None = None) -> ReadingRecordInput | None:
    prompt_label = (
        "Update reading record? [y/N]: " if existing is not None else "Track this book? [y/N]: "
    )
    confirm = input(prompt_label).strip().lower()
    if confirm not in {"y", "yes"}:
        return None

    default_status = existing.status if existing is not None else "to_read"
    statuses = "/".join(VALID_READING_STATUSES)
    raw_status = input(f"Status ({statuses}) [{default_status}]: ").strip() or default_status

    default_rating = existing.rating if existing is not None else None
    rating_hint = str(default_rating) if default_rating is not None else "none"
    raw_rating = input(
        f"Rating (0-10 where 10=5★, '-' to clear, blank to keep {rating_hint}): "
    ).strip()

    default_rereads = existing.rereads if existing is not None else 0
    raw_rereads = input(f"Rereads [{default_rereads}]: ").strip()

    default_read_date = existing.read_date if existing is not None else None
    date_hint = default_read_date or "none"
    raw_read_date = input(
        f"Read date (YYYY-MM-DD, '-' to clear, blank to keep {date_hint}): "
    ).strip()

    default_notes = existing.notes if existing is not None else None
    raw_notes = input("Notes (optional, '-' to clear, blank to keep existing): ").strip()

    try:
        status = validate_reading_status(raw_status)
        if raw_rating == "-":
            rating = None
        else:
            rating = validate_rating(int(raw_rating) if raw_rating else default_rating)
        rereads = validate_rereads(int(raw_rereads) if raw_rereads else default_rereads)
        if raw_read_date == "-":
            read_date = None
        else:
            read_date = validate_read_date(raw_read_date) if raw_read_date else default_read_date
        if raw_notes == "-":
            notes = None
        elif raw_notes:
            notes = validate_notes(raw_notes)
        else:
            notes = default_notes
    except ValueError as exc:
        print(f"Invalid reading record: {exc}")
        return None

    return ReadingRecordInput(
        status=status,
        rating=rating,
        rereads=rereads,
        notes=notes,
        read_date=read_date,
    )


def _handle_isbn_lookup(
    provider: BookProvider,
    repository: BookRepository | None,
) -> None:
    isbn = input("ISBN: ").strip()
    if not validate_isbn(isbn):
        print("Invalid ISBN. Enter a 10- or 13-character ISBN with a valid checksum.")
        return

    book_id: int | None = None
    try:
        book = provider.get_by_isbn(isbn)
    except ProviderUnavailableError as exc:
        print(f"External catalog lookup failed: {exc}")
        book = None
        if repository is None:
            return
        book = prompt_manual_book(isbn)
        if book is None:
            return
        book_id = repository.save_book(book)

    if book is None:
        print("Book not found in local catalog or external providers.")
        if repository is None:
            return
        book = prompt_manual_book(isbn)
        if book is None:
            return
        book_id = repository.save_book(book)

    if repository is None:
        print(format_book(book))
        return

    lookup_isbn = book.isbn or isbn
    existing = repository.get_user_book_by_isbn(DEFAULT_USER_ID, lookup_isbn)
    if existing is not None:
        print(format_user_book(existing))
    else:
        print(format_book(book))

    record_input = prompt_user_book(existing)
    if record_input is None:
        return

    if book_id is None:
        book_id = repository.save_book(book)
    repository.save_user_book(
        user_id=DEFAULT_USER_ID,
        book_id=book_id,
        status=record_input.status,
        rating=record_input.rating,
        rereads=record_input.rereads,
        notes=record_input.notes,
        read_date=record_input.read_date,
    )
    saved_record = repository.get_user_book_by_isbn(DEFAULT_USER_ID, lookup_isbn)
    if saved_record is not None:
        print("Reading record saved.")
        print(format_user_book(saved_record))


def _handle_list_library(repository: BookRepository | None) -> None:
    if repository is None:
        print("Local library is unavailable.")
        return

    records = repository.list_user_books(DEFAULT_USER_ID)
    if not records:
        print("Your library is empty.")
        return

    print("\n\n".join(format_user_book(record) for record in records))


def _handle_title_search(repository: BookRepository | None) -> None:
    if repository is None:
        print("Local library is unavailable.")
        return

    query = input("Title search: ").strip()
    matches = repository.search_by_title(query)
    if not matches:
        print("No matching books found.")
        return

    print("\n\n".join(format_book(book) for book in matches))


def run_cli(
    provider: BookProvider,
    repository: BookRepository | None = None,
) -> None:
    print("Welcome to Book Tracker.")
    print("1. Lookup / Track by ISBN")
    print("2. My Library")
    print("3. Search Local Catalog by Title")
    print("q. Quit")
    try:
        while True:
            choice = input("Choice (1-3, q to quit): ").strip().lower()
            if not choice or choice == "q":
                print("Goodbye.")
                return
            if choice == "1":
                _handle_isbn_lookup(provider, repository)
            elif choice == "2":
                _handle_list_library(repository)
            elif choice == "3":
                _handle_title_search(repository)
            else:
                print("Invalid choice. Enter 1, 2, 3, or q.")
    except (KeyboardInterrupt, EOFError):
        print("\nGoodbye.")


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    try:
        open_library = OpenLibraryClient()
    except ConfigurationError:
        print(
            "Open Library requires a configured USER_AGENT. "
            "Set USER_AGENT in .env; see .env.example."
        )
        return

    try:
        repository = create_repository(resolve_database_url_from_env())
    except (ConfigurationError, OSError, RuntimeError) as exc:
        open_library.close()
        print(f"Database configuration error: {exc}")
        return

    with ExitStack() as stack:
        stack.enter_context(open_library)
        stack.enter_context(repository)
        google_books = stack.enter_context(GoogleBooksClient())
        fallback_provider = FallbackBookProvider([open_library, google_books])
        cached_provider = CachedBookProvider(fallback_provider, repository)
        run_cli(cached_provider, repository=repository)


if __name__ == "__main__":
    main()
