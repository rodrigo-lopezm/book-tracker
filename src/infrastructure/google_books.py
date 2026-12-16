import logging
import os
from types import TracebackType
from typing import Any, Self
from urllib.parse import urlsplit

import httpx
from dotenv import load_dotenv

import src.core.utils as utils
from src.core.errors import ProviderUnavailableError
from src.core.interfaces import BookProvider
from src.core.models import Book
from src.core.normalizers import normalize_book
from src.core.validators import MAX_PAGE_NUMBER

load_dotenv()
logger = logging.getLogger(__name__)


def _matches_isbn(volume_info: dict[str, Any], canonical_isbn: str) -> bool:
    identifiers = volume_info.get("industryIdentifiers")
    if not isinstance(identifiers, list):
        return False

    for entry in identifiers:
        if not isinstance(entry, dict):
            continue
        identifier = entry.get("identifier")
        if (
            isinstance(identifier, str)
            and utils.validate_isbn(identifier)
            and utils.to_isbn13(identifier) == canonical_isbn
        ):
            return True
    return False


def _has_valid_isbn_identifier(volume_info: dict[str, Any]) -> bool:
    identifiers = volume_info.get("industryIdentifiers")
    if not isinstance(identifiers, list):
        return False
    return any(
        isinstance(entry, dict)
        and isinstance(entry.get("identifier"), str)
        and utils.validate_isbn(entry["identifier"])
        for entry in identifiers
    )


def _select_volume_info(items: list[Any], canonical_isbn: str) -> dict[str, Any] | None:
    volume_infos = [
        item["volumeInfo"]
        for item in items
        if isinstance(item, dict) and isinstance(item.get("volumeInfo"), dict)
    ]
    if not volume_infos:
        return None

    for volume_info in volume_infos:
        if _matches_isbn(volume_info, canonical_isbn):
            return volume_info

    for volume_info in volume_infos:
        if not _has_valid_isbn_identifier(volume_info):
            return volume_info
    return None


def _extract_cover_url(volume_info: dict[str, Any]) -> str | None:
    image_links = volume_info.get("imageLinks")
    if not isinstance(image_links, dict):
        return None

    for key in ("thumbnail", "smallThumbnail"):
        raw_url = image_links.get(key)
        if isinstance(raw_url, str) and raw_url.strip():
            url = raw_url.strip()
            if url.lower().startswith("http://"):
                url = f"https://{url[7:]}"
            parsed = urlsplit(url)
            if parsed.scheme.lower() in {"http", "https"} and parsed.netloc:
                return url
    return None


class GoogleBooksClient(BookProvider):
    BASE_URL = "https://www.googleapis.com/books/v1"

    def __init__(
        self,
        client: httpx.Client | None = None,
        api_key: str | None = None,
    ) -> None:
        raw_key = os.getenv("GOOGLE_BOOKS_API_KEY") if api_key is None else api_key
        cleaned_key = raw_key.strip() if isinstance(raw_key, str) else ""
        self._api_key: str | None = cleaned_key or None

        self._owns_client = client is None
        self.client = client or httpx.Client(
            base_url=self.BASE_URL,
            headers={"Accept": "application/json"},
            follow_redirects=False,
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

    def get_by_isbn(self, isbn: str) -> Book | None:
        if not utils.validate_isbn(isbn):
            logger.warning("Invalid ISBN provided: %s", isbn)
            return None

        cleaned_isbn = utils.clean_isbn(isbn)
        canonical_isbn = utils.to_isbn13(cleaned_isbn)
        params: dict[str, str] = {"q": f"isbn:{cleaned_isbn}"}
        headers = {"X-Goog-Api-Key": self._api_key} if self._api_key is not None else None

        try:
            logger.debug("Fetching book data from Google Books for ISBN: %s", cleaned_isbn)
            response = self.client.get("/volumes", params=params, headers=headers)
            if response.status_code == 404:
                logger.info("Book not found in Google Books for ISBN: %s", cleaned_isbn)
                return None
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as exc:
            status_code = exc.response.status_code
            logger.error(
                "Google Books HTTP %s error for ISBN %s",
                status_code,
                cleaned_isbn,
            )
            raise ProviderUnavailableError(
                f"Google Books returned HTTP {status_code}.",
                provider="google_books",
                status_code=status_code,
            ) from exc
        except httpx.TimeoutException as exc:
            logger.error(
                "Google Books request timed out for ISBN %s (%s)",
                cleaned_isbn,
                type(exc).__name__,
            )
            raise ProviderUnavailableError(
                "Google Books request timed out.",
                provider="google_books",
            ) from exc
        except httpx.HTTPError as exc:
            logger.error(
                "Google Books request failed for ISBN %s (%s)",
                cleaned_isbn,
                type(exc).__name__,
            )
            raise ProviderUnavailableError(
                "Google Books could not be reached.",
                provider="google_books",
            ) from exc
        except ValueError as exc:
            logger.error(
                "Malformed JSON payload from Google Books for ISBN %s (%s)",
                cleaned_isbn,
                type(exc).__name__,
            )
            raise ProviderUnavailableError(
                "Google Books returned an unexpected response.",
                provider="google_books",
            ) from exc

        if not isinstance(data, dict):
            logger.error(
                "Unexpected non-object JSON payload from Google Books for %s", cleaned_isbn
            )
            raise ProviderUnavailableError(
                "Google Books returned an unexpected response.",
                provider="google_books",
            )

        items = data.get("items")
        if not isinstance(items, list) or not items:
            logger.info("Book not found in Google Books for ISBN: %s", cleaned_isbn)
            return None

        volume_info = _select_volume_info(items, canonical_isbn)
        if volume_info is None:
            logger.info("No valid volume metadata in Google Books for ISBN: %s", cleaned_isbn)
            return None

        raw_title = volume_info.get("title")
        title = raw_title if isinstance(raw_title, str) else ""

        raw_authors = volume_info.get("authors")
        authors = (
            [author for author in raw_authors if isinstance(author, str)]
            if isinstance(raw_authors, list)
            else []
        )

        raw_categories = volume_info.get("categories")
        genres = (
            [category for category in raw_categories if isinstance(category, str)]
            if isinstance(raw_categories, list)
            else []
        )

        raw_publish_date = volume_info.get("publishedDate")
        publish_date = raw_publish_date if isinstance(raw_publish_date, str) else None

        raw_language = volume_info.get("language")
        language = raw_language if isinstance(raw_language, str) else None

        raw_publisher = volume_info.get("publisher")
        publisher = raw_publisher if isinstance(raw_publisher, str) else None

        raw_pages = volume_info.get("pageCount")
        page_count = (
            raw_pages
            if isinstance(raw_pages, int)
            and not isinstance(raw_pages, bool)
            and 1 <= raw_pages <= MAX_PAGE_NUMBER
            else None
        )

        return normalize_book(
            Book(
                isbn=canonical_isbn,
                title=title,
                authors=authors,
                genres=genres,
                publish_date=publish_date,
                cover_url=_extract_cover_url(volume_info),
                language=language,
                publisher=publisher,
                page_count=page_count,
                source="google_books",
            )
        )
