"""Retroactively normalize existing books_catalog and works records in SQLite.

Usage:
    uv run python scripts/normalize_catalog.py
    uv run python scripts/normalize_catalog.py --dry-run
    uv run python scripts/normalize_catalog.py --refresh-missing
    uv run python scripts/normalize_catalog.py --db path/to/books.db
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
import tempfile
from contextlib import ExitStack, closing
from dataclasses import replace
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.core.errors import ConfigurationError  # noqa: E402
from src.core.interfaces import BookProvider  # noqa: E402
from src.core.providers import FallbackBookProvider  # noqa: E402
from src.infrastructure.database import (  # noqa: E402
    DEFAULT_DATABASE_PATH,
    CatalogNormalizationSummary,
    SQLiteBookRepository,
)
from src.infrastructure.google_books import GoogleBooksClient  # noqa: E402
from src.infrastructure.open_library import OpenLibraryClient  # noqa: E402


def _copy_sqlite_database(source_path: Path, target_path: Path) -> None:
    with (
        closing(sqlite3.connect(source_path)) as source_conn,
        closing(sqlite3.connect(target_path)) as target_conn,
    ):
        source_conn.backup(target_conn)


def run_normalization(
    database_path: str | Path = DEFAULT_DATABASE_PATH,
    *,
    dry_run: bool = False,
    provider: BookProvider | None = None,
) -> CatalogNormalizationSummary:
    db_path = Path(database_path)
    if not db_path.exists():
        raise FileNotFoundError(f"Database file not found: {db_path}")

    if dry_run:
        with tempfile.TemporaryDirectory() as temp_dir:
            scratch_path = Path(temp_dir) / db_path.name
            _copy_sqlite_database(db_path, scratch_path)
            with SQLiteBookRepository(scratch_path) as repository:
                summary = repository.normalize_catalog(provider=provider)
        return replace(summary, dry_run=True)

    with SQLiteBookRepository(db_path) as repository:
        return repository.normalize_catalog(provider=provider)


def _build_refresh_provider(stack: ExitStack) -> BookProvider:
    load_dotenv()
    providers: list[BookProvider] = []
    try:
        providers.append(stack.enter_context(OpenLibraryClient()))
    except ConfigurationError as exc:
        print(f"Warning: skipping Open Library ({exc})", file=sys.stderr)
    providers.append(stack.enter_context(GoogleBooksClient()))
    return FallbackBookProvider(providers)


def format_summary(summary: CatalogNormalizationSummary, database_path: Path) -> str:
    mode = "DRY RUN (no changes written)" if summary.dry_run else "APPLIED"
    lines = [
        f"Catalog Normalization [{mode}] - {database_path}",
        f"  Editions scanned:        {summary.editions_scanned}",
        f"  Editions updated:        {summary.editions_updated}",
        f"  Editions API-refreshed:  {summary.editions_refreshed}",
        f"  Works updated:           {summary.works_updated}",
        f"  Works merged:            {summary.works_merged}",
    ]
    if summary.skipped_isbn_conflicts:
        lines.append(f"  Skipped ISBN conflicts:  {summary.skipped_isbn_conflicts}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Retroactively normalize existing books_catalog and works rows."
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DATABASE_PATH,
        help="Path to the SQLite database file (default: data/books.db).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview changes on a temporary copy without modifying the database.",
    )
    parser.add_argument(
        "--refresh-missing",
        action="store_true",
        help=(
            "Query configured API providers to fill missing work_id, format, "
            "language, or publisher."
        ),
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")

    try:
        with ExitStack() as stack:
            provider = _build_refresh_provider(stack) if args.refresh_missing else None
            summary = run_normalization(args.db, dry_run=args.dry_run, provider=provider)
    except (FileNotFoundError, sqlite3.Error, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Catalog normalization interrupted.", file=sys.stderr)
        return 130

    print(format_summary(summary, args.db))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
