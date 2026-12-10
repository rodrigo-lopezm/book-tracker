from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import unquote, urlsplit

from src.core.errors import ConfigurationError
from src.core.interfaces import BookRepository
from src.infrastructure.database import DEFAULT_DATABASE_PATH, SQLiteBookRepository
from src.infrastructure.postgres import PostgresBookRepository

DatabaseBackend = Literal["sqlite", "postgres"]


@dataclass(frozen=True)
class DatabaseConfig:
    backend: DatabaseBackend
    sqlite_path: str | Path | None = None
    postgres_dsn: str | None = None


def parse_database_url(
    database_url: str | None,
    *,
    fallback_sqlite_path: str | Path | None = None,
) -> DatabaseConfig:
    """Parse DATABASE_URL into a validated SQLite or PostgreSQL backend config.

    Never echoes credentials from DATABASE_URL in raised ConfigurationError messages.
    """
    if database_url is None or not database_url.strip():
        resolved = (
            fallback_sqlite_path if fallback_sqlite_path is not None else DEFAULT_DATABASE_PATH
        )
        return DatabaseConfig(backend="sqlite", sqlite_path=resolved)

    raw = database_url.strip()
    if raw == ":memory:":
        return DatabaseConfig(backend="sqlite", sqlite_path=":memory:")

    if "://" not in raw:
        raise ConfigurationError(
            "Invalid DATABASE_URL format. Expected a sqlite:/// or postgresql:// URL."
        )

    scheme_part, remainder = raw.split("://", 1)
    scheme = scheme_part.lower()

    if scheme == "sqlite":
        if not remainder.startswith("/"):
            raise ConfigurationError(
                "Invalid SQLite DATABASE_URL. Use sqlite:///:memory:, "
                "sqlite:///relative/path.db, or sqlite:////absolute/path.db."
            )
        raw_path = unquote(remainder[1:])
        if not raw_path:
            raise ConfigurationError(
                "SQLite DATABASE_URL must specify a database path or :memory:."
            )
        if raw_path == ":memory:":
            return DatabaseConfig(backend="sqlite", sqlite_path=":memory:")
        return DatabaseConfig(backend="sqlite", sqlite_path=Path(raw_path))

    if scheme in {"postgresql", "postgres", "postgresql+psycopg"}:
        normalized_dsn = f"postgresql://{remainder}"
        parsed = urlsplit(normalized_dsn)
        if not parsed.hostname:
            raise ConfigurationError("PostgreSQL DATABASE_URL must include a hostname.")
        return DatabaseConfig(backend="postgres", postgres_dsn=normalized_dsn)

    raise ConfigurationError(
        f"Unsupported DATABASE_URL scheme {scheme!r}. Supported schemes: sqlite, postgresql."
    )


def resolve_database_url_from_env() -> str | None:
    configured_url = os.getenv("DATABASE_URL")
    if configured_url and configured_url.strip():
        return configured_url.strip()
    return None


def create_repository(
    database_url: str | None = None,
    *,
    fallback_sqlite_path: str | Path | None = None,
    sqlite_check_same_thread: bool = True,
) -> BookRepository:
    config = parse_database_url(database_url, fallback_sqlite_path=fallback_sqlite_path)
    if config.backend == "sqlite":
        assert config.sqlite_path is not None
        return SQLiteBookRepository(
            config.sqlite_path,
            check_same_thread=sqlite_check_same_thread,
        )

    assert config.postgres_dsn is not None
    return PostgresBookRepository(config.postgres_dsn)
