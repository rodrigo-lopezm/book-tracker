import logging
import os
import time
from types import TracebackType
from typing import Self

import httpx
from dotenv import load_dotenv

import src.core.utils as utils
from src.core.errors import ConfigurationError, ProviderUnavailableError
from src.core.interfaces import BookProvider
from src.core.models import Book
from src.core.normalizers import normalize_book, normalize_book_format
from src.core.validators import MAX_PAGE_NUMBER

DEFAULT_USER_AGENT = "BookTracker/1.0 (unconfigured@example.com)"
COVERS_URL = "https://covers.openlibrary.org/b/id"
COVER_SIZE = "M"  # S, M or L
_MAX_AUTHOR_LOOKUPS = 8
_AUTHOR_LOOKUP_BUDGET_SECONDS = 8.0
load_dotenv()
logger = logging.getLogger(__name__)


class OpenLibraryClient(BookProvider):
    BASE_URL = "https://openlibrary.org"

    def __init__(self, client: httpx.Client | None = None):
        raw_user_agent = os.getenv("USER_AGENT", DEFAULT_USER_AGENT)
        user_agent = raw_user_agent.strip() if isinstance(raw_user_agent, str) else ""
        if not user_agent or user_agent == DEFAULT_USER_AGENT:
            raise ConfigurationError(
                "User-Agent header is not configured, check your environment variables."
            )

        self._owns_client = client is None
        self.client = client or httpx.Client(
            base_url=self.BASE_URL,
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            follow_redirects=True,
            timeout=10.0,
        )

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def _author_name(self, author_key: str) -> str | None:
        """Resolve an author key (e.g. "/authors/OL23919A") to a name; None if the lookup fails."""
        cleaned_key = author_key.strip() if isinstance(author_key, str) else ""
        if not cleaned_key.startswith("/authors/") or "://" in cleaned_key or ".." in cleaned_key:
            logger.warning("Ignoring unexpected Open Library author key: %r", author_key)
            return None
        try:
            response = self.client.get(f"{cleaned_key}.json")
            response.raise_for_status()
            payload = response.json()
        except (httpx.HTTPError, ValueError) as e:
            logger.warning("Author lookup failed for %s: %s", cleaned_key, e)
            return None

        if not isinstance(payload, dict):
            return None
        name = payload.get("name")
        return name if isinstance(name, str) else None

    def get_by_isbn(self, isbn: str) -> Book | None:
        if not utils.validate_isbn(isbn):
            logger.warning("Invalid ISBN provided: %s", isbn)
            return None

        clean_isbn = utils.clean_isbn(isbn)
        url = f"/isbn/{clean_isbn}.json?default=false"
        try:
            logger.debug("Fetching book data from Open Library for URL: %s", url)
            response = self.client.get(url)
            if response.status_code == 404:
                logger.info("Book not found in Open Library for ISBN: %s", clean_isbn)
                return None
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as e:
            status_code = e.response.status_code
            logger.error("Open Library HTTP %s error for URL %s", status_code, url)
            raise ProviderUnavailableError(
                f"Open Library returned HTTP {status_code}.",
                provider="open_library",
                status_code=status_code,
            ) from e
        except httpx.TimeoutException as e:
            logger.error("Open Library request timed out for URL %s: %s", url, e)
            raise ProviderUnavailableError(
                "Open Library request timed out.",
                provider="open_library",
            ) from e
        except httpx.HTTPError as e:
            logger.error("Open Library network request failed for URL %s: %s", url, e)
            raise ProviderUnavailableError(
                "Open Library could not be reached.",
                provider="open_library",
            ) from e
        except ValueError as e:
            logger.error("Malformed JSON payload from Open Library for URL %s: %s", url, e)
            raise ProviderUnavailableError(
                "Open Library returned an unexpected response.",
                provider="open_library",
            ) from e

        if not isinstance(data, dict):
            logger.error("Unexpected non-object JSON payload for URL %s", url)
            raise ProviderUnavailableError(
                "Open Library returned an unexpected response.",
                provider="open_library",
            )

        raw_authors = data.get("authors")
        author_entries = raw_authors if isinstance(raw_authors, list) else []
        author_keys = [
            entry["key"]
            for entry in author_entries
            if isinstance(entry, dict) and isinstance(entry.get("key"), str)
        ][:_MAX_AUTHOR_LOOKUPS]
        author_deadline = time.monotonic() + _AUTHOR_LOOKUP_BUDGET_SECONDS
        names: list[str] = []
        for author_key in author_keys:
            if time.monotonic() >= author_deadline:
                logger.warning("Author lookup time budget exhausted for ISBN %s", clean_isbn)
                break
            resolved_name = self._author_name(author_key)
            if resolved_name:
                names.append(resolved_name)

        raw_covers = data.get("covers")
        cover_entries = raw_covers if isinstance(raw_covers, list) else []
        cover_id = next(
            (c for c in cover_entries if isinstance(c, int) and not isinstance(c, bool) and c > 0),
            None,
        )  # -1 means "no cover"

        raw_title = data.get("title")
        title = raw_title if isinstance(raw_title, str) else ""

        raw_publish_date = data.get("publish_date")
        publish_date = raw_publish_date if isinstance(raw_publish_date, str) else None

        raw_subjects = data.get("subjects")
        genres = (
            [subject for subject in raw_subjects if isinstance(subject, str)]
            if isinstance(raw_subjects, list)
            else []
        )

        raw_works = data.get("works")
        work_id = (
            next(
                (
                    entry["key"]
                    for entry in raw_works
                    if isinstance(entry, dict)
                    and isinstance(entry.get("key"), str)
                    and entry["key"].strip()
                ),
                None,
            )
            if isinstance(raw_works, list)
            else None
        )

        raw_languages = data.get("languages")
        language = (
            next(
                (
                    entry["key"]
                    for entry in raw_languages
                    if isinstance(entry, dict)
                    and isinstance(entry.get("key"), str)
                    and entry["key"].strip()
                ),
                None,
            )
            if isinstance(raw_languages, list)
            else None
        )

        raw_publishers = data.get("publishers")
        publisher = (
            next(
                (pub for pub in raw_publishers if isinstance(pub, str) and pub.strip()),
                None,
            )
            if isinstance(raw_publishers, list)
            else None
        )

        raw_physical_format = data.get("physical_format")
        book_format = (
            normalize_book_format(raw_physical_format)
            if isinstance(raw_physical_format, str)
            else None
        )

        raw_pages = data.get("number_of_pages")
        page_count = (
            raw_pages
            if isinstance(raw_pages, int)
            and not isinstance(raw_pages, bool)
            and 1 <= raw_pages <= MAX_PAGE_NUMBER
            else None
        )

        return normalize_book(
            Book(
                isbn=clean_isbn,
                title=title,
                publish_date=publish_date,
                authors=names,
                genres=genres,
                work_id=work_id,
                cover_url=f"{COVERS_URL}/{cover_id}-{COVER_SIZE}.jpg" if cover_id else None,
                format=book_format,
                language=language,
                publisher=publisher,
                page_count=page_count,
                source="open_library",
            )
        )


def main(isbn: str = "9780044403371") -> Book | None:
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )
    with OpenLibraryClient() as client:
        return client.get_by_isbn(isbn)


if __name__ == "__main__":
    main()
