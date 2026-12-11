import sqlite3
from pathlib import Path

from scripts.normalize_catalog import main, run_normalization
from src.core.interfaces import BookProvider
from src.core.models import Book
from src.infrastructure.database import SQLiteBookRepository


class MappingProvider(BookProvider):
    def __init__(self, books_by_isbn: dict[str, Book]) -> None:
        self._books_by_isbn = books_by_isbn

    def get_by_isbn(self, isbn: str) -> Book | None:
        return self._books_by_isbn.get(isbn)


def _create_legacy_db(db_path: Path) -> None:
    conn = sqlite3.connect(db_path)
    with conn:
        conn.executescript(
            """
            CREATE TABLE books_catalog (
                id INTEGER PRIMARY KEY,
                isbn TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                authors TEXT NOT NULL,
                genres TEXT,
                publish_date TEXT,
                cover_url TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE user_books (
                id INTEGER PRIMARY KEY,
                user_id TEXT NOT NULL,
                book_id INTEGER NOT NULL REFERENCES books_catalog(id) ON DELETE CASCADE,
                status TEXT NOT NULL DEFAULT 'to_read',
                rating INTEGER,
                rereads INTEGER NOT NULL DEFAULT 0 CHECK (rereads >= 0),
                notes TEXT,
                read_date TEXT
            );
            CREATE VIRTUAL TABLE books_catalog_fts
            USING fts5(title, content='books_catalog', content_rowid='id');
            CREATE TRIGGER books_catalog_ai AFTER INSERT ON books_catalog BEGIN
                INSERT INTO books_catalog_fts(rowid, title) VALUES (new.id, new.title);
            END;
            CREATE TRIGGER books_catalog_au AFTER UPDATE OF title ON books_catalog BEGIN
                INSERT INTO books_catalog_fts(books_catalog_fts, rowid, title)
                VALUES ('delete', old.id, old.title);
                INSERT INTO books_catalog_fts(rowid, title) VALUES (new.id, new.title);
            END;
            INSERT INTO books_catalog (isbn, title, authors, genres, publish_date, cover_url)
            VALUES (
                '0441172717',
                '  Dune  ',
                '["Herbert, Frank"]',
                '["Protected DAISY", "Fiction", "Sci-Fi"]',
                'August 1, 1965',
                '  https://example.test/dune.jpg  '
            );
            INSERT INTO user_books (user_id, book_id, status, rating, rereads)
            VALUES ('local', 1, 'completed', 5, 1);
            """
        )
    conn.close()


def test_dry_run_previews_normalization_without_modifying_database(tmp_path: Path) -> None:
    db_path = tmp_path / "books.db"
    _create_legacy_db(db_path)

    summary = run_normalization(db_path, dry_run=True)

    assert summary.dry_run is True
    assert summary.editions_scanned == 1
    assert summary.editions_updated == 1

    # Original file must remain untouched (no works table added, original ISBN-10 intact).
    conn = sqlite3.connect(db_path)
    try:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        assert "works" not in tables
        stored_isbn = conn.execute("SELECT isbn FROM books_catalog WHERE id = 1").fetchone()[0]
        assert stored_isbn == "0441172717"
    finally:
        conn.close()


def test_run_normalization_cleans_legacy_rows_and_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "books.db"
    _create_legacy_db(db_path)

    first = run_normalization(db_path)
    assert first.dry_run is False
    assert first.editions_scanned == 1
    assert first.editions_updated == 1
    assert first.skipped_isbn_conflicts == 0

    with SQLiteBookRepository(db_path) as repo:
        book = repo.get_book_by_isbn("9780441172719")
        assert book == Book(
            isbn="9780441172719",
            title="Dune",
            authors=["Frank Herbert"],
            genres=["Science Fiction"],
            publish_date="1965-08-01",
            cover_url="https://example.test/dune.jpg",
        )
        work = repo.get_work_for_isbn("9780441172719")
        assert work is not None
        assert work.canonical_title == "Dune"
        assert work.authors == ["Frank Herbert"]
        assert work.genres == ["Science Fiction"]
        assert work.first_publish_date == "1965-08-01"
        assert repo.get_user_book_by_isbn("local", "9780441172719") is not None
        assert [match.isbn for match in repo.search_by_title("Dune")] == ["9780441172719"]

    second = run_normalization(db_path)
    assert second.editions_updated == 0
    assert second.works_updated == 0
    assert second.works_merged == 0


def test_run_normalization_with_provider_backfills_edition_fields_and_merges_works(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "books.db"
    with SQLiteBookRepository(db_path) as repo:
        repo.save_book(
            Book(
                isbn="9780451524935",
                title="The Name of the Wind",
                authors=["Patrick Rothfuss"],
                genres=["Fantasy"],
                publish_date="2007",
            )
        )
        repo.save_book(
            Book(
                isbn="9788499890944",
                title="El nombre del viento",
                authors=["Patrick Rothfuss"],
            )
        )
        assert len(repo.list_works()) == 2

    provider = MappingProvider(
        {
            "9780451524935": Book(
                isbn="9780451524935",
                title="Different Title Should Not Clobber",
                authors=["Patrick Rothfuss"],
                work_id="/works/OL8479867W",
                language="/languages/eng",
                publisher="DAW Books,",
            ),
            "9788499890944": Book(
                isbn="9788499890944",
                title="El nombre del viento",
                authors=["Patrick Rothfuss"],
                genres=["Classics", "Fantasy"],
                publish_date="2009",
                work_id="openlibrary:/works/OL8479867W",
                language="es-ES",
                publisher="Plaza & Janes",
            ),
        }
    )

    summary = run_normalization(db_path, provider=provider)
    assert summary.editions_refreshed == 2
    assert summary.works_merged == 1

    with SQLiteBookRepository(db_path) as repo:
        works = repo.list_works()
        assert len(works) == 1
        assert works[0].external_key == "openlibrary:/works/OL8479867W"
        assert works[0].genres == ["Classics", "Fantasy"]
        en_edition = repo.get_book_by_isbn("9780451524935")
        es_edition = repo.get_book_by_isbn("9788499890944")
        assert en_edition is not None
        assert en_edition.title == "The Name of the Wind"
        assert en_edition.language == "en"
        assert en_edition.publisher == "DAW Books"
        assert es_edition is not None
        assert es_edition.language == "es"
        assert es_edition.publisher == "Plaza & Janes"


def test_run_normalization_skips_conflicting_isbn10_duplicate_safely(tmp_path: Path) -> None:
    db_path = tmp_path / "conflict.db"
    _create_legacy_db(db_path)
    conn = sqlite3.connect(db_path)
    with conn:
        conn.execute(
            """
            INSERT INTO books_catalog (isbn, title, authors, genres, publish_date)
            VALUES ('9780441172719', 'Dune', '["Frank Herbert"]', '["Science Fiction"]', '1965')
            """
        )
    conn.close()

    summary = run_normalization(db_path)
    assert summary.skipped_isbn_conflicts == 1


def test_cli_main_returns_error_for_missing_database(tmp_path: Path, capsys) -> None:
    missing = tmp_path / "does_not_exist.db"
    exit_code = main(["--db", str(missing)])
    assert exit_code == 1
    assert "Database file not found" in capsys.readouterr().err


def test_normalize_catalog_merges_colliding_normalized_external_keys(tmp_path: Path) -> None:
    db_path = tmp_path / "colliding_keys.db"
    with SQLiteBookRepository(db_path) as repo:
        with repo._connection:
            repo._connection.execute(
                """
                INSERT INTO works (
                    id, external_key, match_key, canonical_title, authors, genres
                )
                VALUES (
                    1, '/works/OL893415W', '', 'Dune',
                    '["Frank Herbert"]', '["Science Fiction"]'
                )
                """
            )
            repo._connection.execute(
                """
                INSERT INTO works (
                    id, external_key, match_key, canonical_title, authors, genres
                )
                VALUES (
                    2, 'openlibrary:/works/OL893415W', '', 'Dune (ES)',
                    '["Frank Herbert"]', '["Classics"]'
                )
                """
            )
            repo._connection.execute(
                """
                INSERT INTO books_catalog (isbn, work_id, title, authors, genres)
                VALUES ('9780441172719', 1, 'Dune', '["Frank Herbert"]', '["Science Fiction"]')
                """
            )
            repo._connection.execute(
                """
                INSERT INTO books_catalog (isbn, work_id, title, authors, genres)
                VALUES ('9788499890944', 2, 'Dune (ES)', '["Frank Herbert"]', '["Classics"]')
                """
            )

    summary = run_normalization(db_path)
    assert summary.works_merged == 1

    with SQLiteBookRepository(db_path) as repo:
        works = repo.list_works()
        assert len(works) == 1
        assert works[0].external_key == "openlibrary:/works/OL893415W"
        assert works[0].genres == ["Classics", "Science Fiction"]
        assert len(repo.get_work_editions(works[0].id)) == 2


def test_cli_main_dry_run_succeeds_and_prints_summary(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "books.db"
    _create_legacy_db(db_path)

    exit_code = main(["--db", str(db_path), "--dry-run"])
    assert exit_code == 0
    output = capsys.readouterr().out
    assert "DRY RUN" in output
    assert "Editions scanned:" in output


def test_normalize_catalog_normalizes_and_refreshes_literary_form_and_format(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "forms.db"
    with SQLiteBookRepository(db_path) as repo:
        with repo._connection:
            repo._connection.execute(
                """
                INSERT INTO works (
                    match_key, canonical_title, authors, genres, literary_form
                )
                VALUES ('dune|frank herbert', 'Dune', '["Frank Herbert"]', '[]', 'novel')
                """
            )
            repo._connection.execute(
                """
                INSERT INTO books_catalog (isbn, work_id, title, authors)
                VALUES ('9780441172719', 1, 'Dune', '["Frank Herbert"]')
                """
            )

    provider = MappingProvider(
        {
            "9780441172719": Book(
                isbn="9780441172719",
                title="Dune",
                authors=["Frank Herbert"],
                language="en",
                publisher="Chilton Books",
                format="hardcover",
            )
        }
    )
    summary = run_normalization(db_path, provider=provider)
    assert summary.editions_updated == 1
    assert summary.editions_refreshed == 1

    with SQLiteBookRepository(db_path) as repo:
        book = repo.get_book_by_isbn("9780441172719")
        assert book is not None
        assert book.literary_form == "novel"
        assert book.format == "hardcover"


def test_normalize_catalog_refreshes_missing_format_even_when_other_edition_fields_exist(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "format_backfill.db"
    with SQLiteBookRepository(db_path) as repo:
        repo.save_book(
            Book(
                isbn="9780441172719",
                title="Dune",
                authors=["Frank Herbert"],
                genres=["Science Fiction"],
                publish_date="1965-08-01",
                work_id="openlibrary:/works/OL893415W",
                language="en",
                publisher="Chilton Books",
                format=None,
            )
        )

    provider = MappingProvider(
        {
            "9780441172719": Book(
                isbn="9780441172719",
                title="Dune",
                authors=["Frank Herbert"],
                work_id="openlibrary:/works/OL893415W",
                language="en",
                publisher="Chilton Books",
                format="paperback",
            )
        }
    )
    summary = run_normalization(db_path, provider=provider)
    assert summary.editions_refreshed == 1
    assert summary.editions_updated == 1

    with SQLiteBookRepository(db_path) as repo:
        book = repo.get_book_by_isbn("9780441172719")
        assert book is not None
        assert book.format == "paperback"


def test_build_refresh_provider_and_format_summary_conflict_line(
    monkeypatch, capsys, tmp_path: Path
) -> None:
    from contextlib import ExitStack

    from scripts.normalize_catalog import _build_refresh_provider, format_summary
    from src.infrastructure.database import CatalogNormalizationSummary

    monkeypatch.setattr("scripts.normalize_catalog.load_dotenv", lambda: False)
    monkeypatch.delenv("USER_AGENT", raising=False)
    monkeypatch.delenv("GOOGLE_BOOKS_API_KEY", raising=False)

    with ExitStack() as stack:
        provider = _build_refresh_provider(stack)
        assert provider.get_by_isbn("bad-isbn") is None
    assert "Warning: skipping Open Library" in capsys.readouterr().err

    monkeypatch.setenv("USER_AGENT", "BookTrackerTests/1.0 (test@example.com)")
    with ExitStack() as stack:
        provider_with_ol = _build_refresh_provider(stack)
        assert provider_with_ol.get_by_isbn("bad-isbn") is None
    assert capsys.readouterr().err == ""

    rendered = format_summary(
        CatalogNormalizationSummary(
            editions_scanned=2,
            editions_updated=1,
            skipped_isbn_conflicts=1,
        ),
        tmp_path / "books.db",
    )
    assert "Skipped ISBN conflicts:  1" in rendered


def test_normalize_catalog_refreshes_missing_page_count_without_touching_audiobooks(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "page_count_backfill.db"
    with SQLiteBookRepository(db_path) as repo:
        repo.save_book(
            Book(
                isbn="9780441172719",
                title="Dune",
                authors=["Frank Herbert"],
                work_id="openlibrary:/works/OL893415W",
                format="paperback",
                language="en",
                publisher="Ace",
                page_count=None,
            )
        )
        repo.save_book(
            Book(
                isbn="9780451524935",
                title="1984 (Audio)",
                authors=["George Orwell"],
                work_id="openlibrary:/works/OL1168083W",
                format="audiobook",
                duration_minutes=690,
                language="en",
                publisher="Audible",
                page_count=None,
            )
        )

    provider = MappingProvider(
        {
            "9780441172719": Book(
                isbn="9780441172719",
                title="Dune",
                authors=["Frank Herbert"],
                work_id="openlibrary:/works/OL893415W",
                format="paperback",
                language="en",
                publisher="Ace",
                page_count=412,
            ),
            "9780451524935": Book(
                isbn="9780451524935",
                title="1984 (Audio)",
                authors=["George Orwell"],
                work_id="openlibrary:/works/OL1168083W",
                format="audiobook",
                language="en",
                publisher="Audible",
                page_count=328,
            ),
        }
    )

    summary = run_normalization(db_path, provider=provider)
    assert summary.editions_refreshed == 1
    assert summary.editions_updated == 1

    with SQLiteBookRepository(db_path) as repo:
        dune = repo.get_book_by_isbn("9780441172719")
        audio = repo.get_book_by_isbn("9780451524935")
        assert dune is not None
        assert dune.page_count == 412
        assert audio is not None
        assert audio.page_count is None
        assert audio.duration_minutes == 690
