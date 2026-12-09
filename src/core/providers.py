from collections.abc import Sequence

from src.core.interfaces import BookProvider
from src.core.models import Book
from src.core.utils import validate_isbn


class FallbackBookProvider(BookProvider):
    """Queries an ordered sequence of BookProviders and returns the first match."""

    def __init__(self, providers: Sequence[BookProvider]) -> None:
        self._providers = tuple(providers)

    def get_by_isbn(self, isbn: str) -> Book | None:
        if not validate_isbn(isbn):
            return None

        for provider in self._providers:
            book = provider.get_by_isbn(isbn)
            if book is not None:
                return book
        return None
