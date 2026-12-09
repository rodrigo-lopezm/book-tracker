import logging
import re
from collections.abc import Callable

from src.core.errors import ConfigurationError
from src.core.interfaces import BookProvider
from src.core.models import Book
from src.core.normalizers import normalize_book
from src.core.providers import FallbackBookProvider
from src.core.utils import validate_isbn
from src.infrastructure.database import CachedBookProvider, SQLiteBookRepository
from src.infrastructure.google_books import GoogleBooksClient
from src.infrastructure.open_library import OpenLibraryClient


def format_book(book: Book) -> str:
    authors = ", ".join(author for author in book.authors if author) or "Unknown"
    title = book.title or "Unknown"
    publish_date = book.publish_date or "Unknown"
    genres = ", ".join(genre for genre in (book.genres or []) if genre) or "Unknown"
    return f"Title: {title}\nAuthor(s): {authors}\nPublish date: {publish_date}\nGenre(s): {genres}"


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


def run_cli(
    provider: BookProvider,
    save_book: Callable[[Book], object] | None = None,
) -> None:
    print("Welcome to Book Tracker. Enter q or a blank line to quit.")
    try:
        while True:
            response = input("ISBN (q to quit): ").strip()
            if not response or response.lower() == "q":
                print("Goodbye.")
                return

            if not validate_isbn(response):
                print("Invalid ISBN. Enter a 10- or 13-character ISBN with a valid checksum.")
                continue

            book = provider.get_by_isbn(response)
            if book is None:
                print("Book not found or lookup failed.")
                if save_book is not None:
                    manual_book = prompt_manual_book(response)
                    if manual_book is not None:
                        save_book(manual_book)
                        print(format_book(manual_book))
                continue

            print(format_book(book))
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

    with open_library, GoogleBooksClient() as google_books, SQLiteBookRepository() as repository:
        fallback_provider = FallbackBookProvider([open_library, google_books])
        cached_provider = CachedBookProvider(fallback_provider, repository)
        run_cli(cached_provider, save_book=repository.save_book)


if __name__ == "__main__":
    main()
