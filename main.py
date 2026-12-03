import logging

from src.core.errors import ConfigurationError
from src.core.interfaces import BookProvider
from src.core.models import Book
from src.core.utils import validate_isbn
from src.infrastructure.database import CachedBookProvider, SQLiteBookRepository
from src.infrastructure.open_library import OpenLibraryClient


def format_book(book: Book) -> str:
    authors = ", ".join(author for author in book.authors if author) or "Unknown"
    title = book.title or "Unknown"
    publish_date = book.publish_date or "Unknown"
    return f"Title: {title}\nAuthor(s): {authors}\nPublish date: {publish_date}"


def run_cli(provider: BookProvider) -> None:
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
                continue

            print(format_book(book))
    except (KeyboardInterrupt, EOFError):
        print("\nGoodbye.")


def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    try:
        provider = OpenLibraryClient()
    except ConfigurationError:
        print(
            "Open Library requires a configured USER_AGENT. "
            "Set USER_AGENT in .env; see .env.example."
        )
        return

    repository = SQLiteBookRepository()
    try:
        run_cli(CachedBookProvider(provider, repository))
    finally:
        repository.close()


if __name__ == "__main__":
    main()
