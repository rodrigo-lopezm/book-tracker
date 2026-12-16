from collections.abc import Sequence

from src.core.errors import ProviderUnavailableError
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

        errors: list[ProviderUnavailableError] = []
        for provider in self._providers:
            try:
                book = provider.get_by_isbn(isbn)
            except ProviderUnavailableError as exc:
                errors.append(exc)
                continue
            if book is not None:
                return book

        if errors:
            if len(errors) == 1:
                raise errors[0]
            details = "; ".join(str(exc) for exc in errors)
            raise ProviderUnavailableError(
                f"External catalog providers are temporarily unavailable ({details})."
            ) from errors[-1]
        return None
