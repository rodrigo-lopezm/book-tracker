from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from fastapi import Depends

from src.core.errors import ConfigurationError
from src.core.interfaces import BookProvider, BookRepository
from src.core.providers import FallbackBookProvider
from src.infrastructure.database import DEFAULT_DATABASE_PATH
from src.infrastructure.factory import create_repository, resolve_database_url_from_env
from src.infrastructure.google_books import GoogleBooksClient
from src.infrastructure.open_library import OpenLibraryClient

logger = logging.getLogger(__name__)

DEFAULT_LOCAL_USER_ID = "local"


def get_database_url() -> str | None:
    return resolve_database_url_from_env()


def get_database_path() -> Path:
    configured = os.getenv("BOOK_TRACKER_DB_PATH")
    return Path(configured) if configured else DEFAULT_DATABASE_PATH


def get_repository(
    database_url: Annotated[str | None, Depends(get_database_url)],
    database_path: Annotated[Path, Depends(get_database_path)],
) -> Iterator[BookRepository]:
    repository = create_repository(
        database_url,
        fallback_sqlite_path=database_path,
        sqlite_check_same_thread=False,
    )
    try:
        yield repository
    finally:
        repository.close()


def get_external_provider() -> Iterator[BookProvider]:
    load_dotenv()
    with ExitStack() as stack:
        providers: list[BookProvider] = []
        try:
            providers.append(stack.enter_context(OpenLibraryClient()))
        except ConfigurationError as exc:
            logger.warning("Open Library disabled for API lookups: %s", exc)
        providers.append(stack.enter_context(GoogleBooksClient()))
        yield FallbackBookProvider(providers)


def get_current_user_id() -> str:
    return DEFAULT_LOCAL_USER_ID
