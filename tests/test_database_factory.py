from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from src.core.errors import ConfigurationError
from src.core.models import Book
from src.infrastructure.database import DEFAULT_DATABASE_PATH, SQLiteBookRepository
from src.infrastructure.factory import create_repository, parse_database_url
from src.infrastructure.postgres import PostgresBookRepository

DUNE_ISBN13 = "9780441172719"
NINETEEN_EIGHTY_FOUR_ISBN13 = "9780451524935"


class FakePostgresCursor:
    def __init__(
        self,
        *,
        fetchone_result: Any = None,
        fetchall_result: list[Any] | None = None,
        rowcount: int = 1,
    ) -> None:
        self._fetchone_result = fetchone_result
        self._fetchall_result = fetchall_result if fetchall_result is not None else []
        self.rowcount = rowcount

    def fetchone(self) -> Any:
        return self._fetchone_result

    def fetchall(self) -> list[Any]:
        return list(self._fetchall_result)


class FakePostgresConnection:
    def __init__(self, responses: list[FakePostgresCursor] | None = None) -> None:
        self.executed: list[tuple[str, tuple[Any, ...] | None]] = []
        self.executed_many: list[tuple[str, list[tuple[Any, ...]]]] = []
        self._responses = list(responses or [])
        self.transactions_started = 0
        self.closed = False

    @contextmanager
    def transaction(self) -> Iterator[None]:
        self.transactions_started += 1
        yield

    @contextmanager
    def cursor(self) -> Iterator[Any]:
        conn = self

        class _BatchCursor:
            def executemany(self, sql: str, params_seq: list[tuple[Any, ...]]) -> None:
                conn.executed_many.append((sql, list(params_seq)))

        yield _BatchCursor()

    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> FakePostgresCursor:
        self.executed.append((sql, params))
        if self._responses:
            return self._responses.pop(0)
        return FakePostgresCursor()

    def close(self) -> None:
        self.closed = True


def test_parse_database_url_supports_sqlite_and_postgres_variants(tmp_path: Path) -> None:
    default_cfg = parse_database_url(None)
    assert default_cfg.backend == "sqlite"
    assert default_cfg.sqlite_path == DEFAULT_DATABASE_PATH

    fallback_cfg = parse_database_url("   ", fallback_sqlite_path=tmp_path / "custom.db")
    assert fallback_cfg.backend == "sqlite"
    assert fallback_cfg.sqlite_path == tmp_path / "custom.db"

    mem_cfg = parse_database_url("sqlite:///:memory:")
    assert mem_cfg.backend == "sqlite"
    assert mem_cfg.sqlite_path == ":memory:"

    rel_cfg = parse_database_url("sqlite:///data/local.db")
    assert rel_cfg.backend == "sqlite"
    assert rel_cfg.sqlite_path == Path("data/local.db")

    abs_cfg = parse_database_url("sqlite:////var/lib/book-tracker/books.db")
    assert abs_cfg.backend == "sqlite"
    assert abs_cfg.sqlite_path == Path("/var/lib/book-tracker/books.db")

    pg_cfg = parse_database_url("postgresql://reader:pass@db.example.com:5432/books")
    assert pg_cfg.backend == "postgres"
    assert pg_cfg.postgres_dsn == "postgresql://reader:pass@db.example.com:5432/books"

    alias_cfg = parse_database_url("postgres://reader:pass@db.example.com/books")
    assert alias_cfg.backend == "postgres"
    assert alias_cfg.postgres_dsn == "postgresql://reader:pass@db.example.com/books"

    driver_cfg = parse_database_url("postgresql+psycopg://reader:pass@db.example.com/books")
    assert driver_cfg.backend == "postgres"
    assert driver_cfg.postgres_dsn == "postgresql://reader:pass@db.example.com/books"


@pytest.mark.parametrize(
    "bad_url",
    [
        "not-a-url",
        "sqlite://",
        "sqlite://relative.db",
        "sqlite:///",
        "postgresql:///missing_host",
        "mysql://user:topsecretpassword@db.example.com/books",
    ],
)
def test_parse_database_url_rejects_invalid_urls_without_leaking_secrets(bad_url: str) -> None:
    with pytest.raises(ConfigurationError) as exc_info:
        parse_database_url(bad_url)
    assert "topsecretpassword" not in str(exc_info.value)


def test_create_repository_routes_sqlite_and_postgres(monkeypatch, tmp_path: Path) -> None:
    db_file = tmp_path / "factory.db"
    sqlite_url = f"sqlite:///{db_file.as_posix()}"
    with create_repository(sqlite_url) as repo:
        assert isinstance(repo, SQLiteBookRepository)
        repo.save_book(Book(isbn=DUNE_ISBN13, title="Dune", authors=["Frank Herbert"]))
        loaded = repo.get_book_by_isbn(DUNE_ISBN13)
        assert loaded is not None
        assert loaded.title == "Dune"

    captured: dict[str, str] = {}

    class StubPostgresRepo:
        def __init__(self, dsn: str) -> None:
            captured["dsn"] = dsn

        def close(self) -> None:
            pass

    monkeypatch.setattr("src.infrastructure.factory.PostgresBookRepository", StubPostgresRepo)
    repo = create_repository("postgres://user:pass@pg.example.com:5432/books")
    assert isinstance(repo, StubPostgresRepo)
    assert captured["dsn"] == "postgresql://user:pass@pg.example.com:5432/books"


def test_postgres_repository_initializes_schema_and_uses_parameterized_queries() -> None:
    from src.infrastructure.postgres import _POSTGRES_SCHEMA_STATEMENTS

    conn = FakePostgresConnection()
    with PostgresBookRepository(connection=conn, initialize_schema=True) as repo:
        assert conn.transactions_started == 1
        assert len(conn.executed) == len(_POSTGRES_SCHEMA_STATEMENTS)
        ddl = "\n".join(sql for sql, _ in conn.executed)
        assert "CREATE TABLE IF NOT EXISTS users" in ddl
        assert "ALTER TABLE users ADD COLUMN IF NOT EXISTS username TEXT" in ddl
        assert "ALTER TABLE users ADD COLUMN IF NOT EXISTS display_name TEXT" in ddl
        assert "ALTER TABLE users ADD COLUMN IF NOT EXISTS role TEXT" in ddl
        assert "idx_users_username_lower" in ddl
        assert "CREATE TABLE IF NOT EXISTS user_oauth_accounts" in ddl
        assert "idx_user_oauth_accounts_user_id" in ddl
        assert "CREATE TABLE IF NOT EXISTS works" in ddl
        assert "INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY" in ddl
        assert "ALTER TABLE works ADD COLUMN IF NOT EXISTS literary_form TEXT" in ddl
        assert "CREATE TABLE IF NOT EXISTS books_catalog" in ddl
        assert "ALTER TABLE books_catalog ALTER COLUMN isbn DROP NOT NULL" in ddl
        assert "ALTER TABLE books_catalog ADD COLUMN IF NOT EXISTS format TEXT" in ddl
        assert "ALTER TABLE books_catalog ADD COLUMN IF NOT EXISTS page_count INTEGER" in ddl
        assert "ALTER TABLE books_catalog ADD COLUMN IF NOT EXISTS duration_minutes INTEGER" in ddl
        assert "ALTER TABLE books_catalog ADD COLUMN IF NOT EXISTS source TEXT" in ddl
        assert "ALTER TABLE books_catalog ADD COLUMN IF NOT EXISTS created_by_user_id TEXT" in ddl
        assert "books_catalog_isbn_nonblank_check" in ddl
        assert "books_catalog_format_check" in ddl
        assert "ALTER TABLE books_catalog DROP COLUMN literary_form" in ddl
        assert "USING GIN (to_tsvector('simple', title))" in ddl
        assert "CREATE TABLE IF NOT EXISTS user_books" in ddl
        assert "REFERENCES users(id) ON DELETE CASCADE" in ddl
        assert "REFERENCES books_catalog(id) ON DELETE RESTRICT" in ddl
        assert "user_books_user_id_fkey" in ddl
        assert "user_books_book_id_fkey" in ddl
        assert "user_books_rating_check" in ddl
        assert "CREATE TABLE IF NOT EXISTS reading_sessions" in ddl
        assert "idx_reading_sessions_user_book_date" in ddl
        assert "idx_reading_sessions_date" in ddl
        assert "CREATE TABLE IF NOT EXISTS user_book_overrides" in ddl
        assert "idx_user_book_overrides_book_id" in ddl
        assert "idx_user_book_overrides_user_id" in ddl
        assert "JSONB" in ddl
        assert repo is not None
    assert conn.closed is True


def test_postgres_repository_save_book_and_work_resolution_contract() -> None:
    conn = FakePostgresConnection(
        responses=[
            FakePostgresCursor(fetchone_result=None),  # existing catalog check
            FakePostgresCursor(fetchone_result=None),  # work lookup by external_key
            FakePostgresCursor(fetchone_result=None),  # work lookup by match_key
            FakePostgresCursor(fetchone_result={"id": 11}),  # INSERT INTO works RETURNING id
            FakePostgresCursor(),  # INSERT INTO books_catalog ON CONFLICT DO NOTHING
            FakePostgresCursor(fetchone_result={"id": 42}),  # SELECT id FROM books_catalog
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)
    book_id = repo.save_book(
        Book(
            isbn="0441172717",
            title="Dune",
            authors=["Frank Herbert"],
            genres=["Science Fiction"],
            publish_date="1965",
            work_id="/works/OL893415W",
            literary_form="  Novel  ",  # type: ignore[arg-type]
            format="hardcover",
            page_count=412,
            language="en-US",
            publisher="Ace Books",
            source="open_library",
        )
    )
    assert book_id == 42
    assert conn.transactions_started == 1
    assert any("RETURNING id" in sql for sql, _ in conn.executed)
    assert any("ON CONFLICT(isbn) DO NOTHING" in sql for sql, _ in conn.executed)
    # Work receives literary_form as canonical lowercase enum
    insert_work_sql, insert_work_params = conn.executed[3]
    assert "literary_form" in insert_work_sql
    assert insert_work_params is not None
    assert insert_work_params[6] == "novel"
    # Canonical ISBN-13, format, page_count, normalized language, and source passed as parameters
    insert_book_sql, insert_book_params = conn.executed[4]
    assert "%s::jsonb" in insert_book_sql
    assert insert_book_params is not None
    assert insert_book_params[0] == DUNE_ISBN13
    assert insert_book_params[1] == 11
    assert insert_book_params[6] == "hardcover"
    assert insert_book_params[7] == 412
    assert insert_book_params[8] is None
    assert insert_book_params[9] == "en"
    assert insert_book_params[12] == "open_library"


def test_postgres_repository_save_book_without_isbn_uses_standard_insert() -> None:
    conn = FakePostgresConnection(
        responses=[
            FakePostgresCursor(),  # _ensure_user for created_by_user_id
            FakePostgresCursor(fetchone_result=None),  # work lookup by match_key
            FakePostgresCursor(fetchone_result={"id": 21}),  # INSERT INTO works RETURNING id
            FakePostgresCursor(fetchone_result={"id": 88}),  # INSERT books_catalog RETURNING id
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)
    book_id = repo.save_book(
        Book(
            isbn="   ",
            title="Self-Published Zine",
            authors=["Indie Author"],
            literary_form="essay",
            format="audiobook",
            duration_minutes=95,
            source="manual",
            created_by_user_id="alice",
        )
    )
    assert book_id == 88
    assert conn.transactions_started == 1
    assert "INSERT INTO users" in conn.executed[0][0]
    insert_book_sql, insert_book_params = conn.executed[3]
    assert "ON CONFLICT(isbn)" not in insert_book_sql
    assert "RETURNING id" in insert_book_sql
    assert insert_book_params is not None
    assert insert_book_params[0] is None
    assert insert_book_params[6] == "audiobook"
    assert insert_book_params[8] == 95
    assert insert_book_params[12] == "manual"
    assert insert_book_params[13] == "alice"


def test_postgres_repository_query_user_books_filters_sorts_and_paginates_safely() -> None:
    sample_row = {
        "user_book_id": 7,
        "user_id": "local",
        "status": "completed",
        "rating": 5,
        "rereads": 2,
        "notes": "Masterpiece",
        "read_date": "2025-08-01",
        "isbn": DUNE_ISBN13,
        "title": "Dune",
        "authors": ["Frank Herbert"],
        "genres": ["Science Fiction"],
        "publish_date": "1965-08-01",
        "literary_form": "novel",
        "format": "hardcover",
        "page_count": 412,
        "duration_minutes": None,
        "language": "en",
        "publisher": "Ace",
        "cover_url": None,
        "source": "open_library",
        "created_by_user_id": None,
        "work_external_key": "/works/OL893415W",
    }
    conn = FakePostgresConnection(
        responses=[
            FakePostgresCursor(fetchone_result={"total": 1}),
            FakePostgresCursor(fetchall_result=[sample_row]),
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)
    items, total = repo.query_user_books(
        "local",
        q="100% herbert",
        title="Dune",
        author="Herbert",
        genre="sci-fi",
        status="Completed",
        min_rating=4,
        language="en-US",
        literary_form="Novel",
        book_format="Hardcover",
        sort_by="rating",
        sort_dir="desc",
        limit=10,
        offset=5,
    )
    assert total == 1
    assert len(items) == 1
    assert items[0].book.isbn == DUNE_ISBN13
    assert items[0].book.authors == ["Frank Herbert"]
    assert items[0].book.genres == ["Science Fiction"]
    assert items[0].book.literary_form == "novel"
    assert items[0].book.format == "hardcover"
    assert items[0].book.page_count == 412
    assert items[0].rating == 5

    count_sql, count_params = conn.executed[0]
    select_sql, select_params = conn.executed[1]
    assert "ILIKE %s ESCAPE '\\'" in count_sql
    assert "LEFT JOIN works ON works.id = books_catalog.work_id" in count_sql
    assert "LEFT JOIN user_book_overrides ubo" in count_sql
    assert "jsonb_array_elements_text(COALESCE(ubo.genres, books_catalog.genres))" in count_sql
    assert "COALESCE(ubo.literary_form, works.literary_form) = %s" in count_sql
    assert "COALESCE(ubo.format, books_catalog.format) = %s" in count_sql
    assert "user_books.rating DESC NULLS LAST" in select_sql
    assert "LIMIT %s OFFSET %s" in select_sql
    # User input must only exist in params, never interpolated into SQL
    assert "100%" not in select_sql
    assert "Science Fiction" not in select_sql
    assert count_params is not None
    assert "%100\\% herbert%" in count_params
    assert "Science Fiction" in count_params
    assert "en" in count_params
    assert "novel" in count_params
    assert "hardcover" in count_params
    assert select_params is not None
    assert select_params[-2:] == (10, 5)

    # Unrecognized genre returns 0 matches without querying "Other"
    executed_before = len(conn.executed)
    empty_items, empty_total = repo.query_user_books("local", genre="Poetry")
    assert empty_items == []
    assert empty_total == 0
    assert len(conn.executed) == executed_before

    with pytest.raises(ValueError, match="Invalid sort options"):
        repo.query_user_books("local", sort_by="rating; DROP TABLE works;")
    with pytest.raises(ValueError, match="limit"):
        repo.query_user_books("local", limit=101)
    with pytest.raises(ValueError, match="offset"):
        repo.query_user_books("local", offset=-1)
    with pytest.raises(ValueError, match="Invalid format"):
        repo.query_user_books("local", book_format="Scroll")
    with pytest.raises(ValueError, match="Invalid literary form"):
        repo.query_user_books("local", literary_form="fanfic")


def test_postgres_repository_works_rankings_and_crud_contract() -> None:
    ranking_row = {
        "work_id": 3,
        "external_key": "/works/OL1168083W",
        "match_key": "1984|george orwell",
        "canonical_title": "1984",
        "authors": ["George Orwell"],
        "genres": ["Classics", "Science Fiction"],
        "first_publish_date": "1949-06-08",
        "literary_form": "novel",
        "edition_count": 2,
        "tracked_editions": 2,
        "best_rating": 5,
        "average_rating": 4.5,
        "total_rereads": 3,
        "tracked_isbns": f"{NINETEEN_EIGHTY_FOUR_ISBN13},{DUNE_ISBN13}",
    }
    conn = FakePostgresConnection(
        responses=[
            FakePostgresCursor(fetchone_result={"total": 1}),
            FakePostgresCursor(fetchall_result=[ranking_row]),
            FakePostgresCursor(),  # _ensure_user
            FakePostgresCursor(fetchone_result={"id": 99}),  # save_user_book
            FakePostgresCursor(
                fetchone_result={
                    "record_id": 99,
                    "book_id": 42,
                    "isbn": DUNE_ISBN13,
                    "work_id": 3,
                    "created_by_user_id": None,
                }
            ),  # delete_user_book target lookup
            FakePostgresCursor(rowcount=1),  # DELETE FROM user_books
            FakePostgresCursor(rowcount=0),  # DELETE FROM user_book_overrides
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    rankings, total = repo.query_user_work_rankings("local", limit=5, offset=0)
    assert total == 1
    assert len(rankings) == 1
    assert rankings[0].work.canonical_title == "1984"
    assert rankings[0].work.literary_form == "novel"
    assert rankings[0].average_rating == 4.5
    assert rankings[0].isbns == sorted([DUNE_ISBN13, NINETEEN_EIGHTY_FOUR_ISBN13])
    assert "STRING_AGG" in conn.executed[1][0]
    assert "NULLS LAST" in conn.executed[1][0]

    record_id = repo.save_user_book("local", 42, status="completed", rating=5, rereads=1)
    assert record_id == 99
    assert "INSERT INTO users" in conn.executed[2][0]
    assert "ON CONFLICT(user_id, book_id) DO UPDATE" in conn.executed[3][0]

    assert repo.delete_user_book("local", "0441172717") is True
    assert any("DELETE FROM user_books" in sql for sql, _ in conn.executed)
    assert any("DELETE FROM user_book_overrides" in sql for sql, _ in conn.executed)
    assert repo.delete_user_book("local", "not-an-isbn") is False


def test_postgres_dsn_connects_with_autocommit_and_initializes_schema_once_per_dsn(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.infrastructure import postgres as pg_module

    pg_module._reset_initialized_dsns()
    connect_calls: list[tuple[str, dict[str, Any]]] = []
    connections: list[FakePostgresConnection] = []

    def fake_connect(dsn: str, **kwargs: Any) -> FakePostgresConnection:
        connect_calls.append((dsn, kwargs))
        conn = FakePostgresConnection()
        connections.append(conn)
        return conn

    monkeypatch.setattr(pg_module, "psycopg", SimpleNamespace(connect=fake_connect))

    try:
        with PostgresBookRepository("postgresql://u:p@db.example.com:5432/books"):
            pass
        with PostgresBookRepository("postgresql://u:p@db.example.com:5432/books"):
            pass

        assert len(connect_calls) == 2
        assert connect_calls[0][1]["autocommit"] is True
        assert connect_calls[0][1]["connect_timeout"] == 10
        assert connect_calls[1][1]["autocommit"] is True
        # First repo initializes the DDL statements (with advisory lock); second reuses marker.
        assert "pg_advisory_xact_lock" in connections[0].executed[0][0]
        assert len(connections[0].executed) == len(pg_module._POSTGRES_SCHEMA_STATEMENTS)
        assert connections[0].transactions_started == 1
        assert len(connections[1].executed) == 0
        assert connections[1].transactions_started == 0
    finally:
        pg_module._reset_initialized_dsns()


def test_postgres_repository_full_method_contract_and_patch_user_book() -> None:
    book_row = {
        "isbn": DUNE_ISBN13,
        "title": "Dune",
        "authors": ["Frank Herbert"],
        "genres": ["Science Fiction"],
        "publish_date": "1965-08-01",
        "literary_form": "novel",
        "format": "paperback",
        "page_count": 412,
        "duration_minutes": None,
        "language": "en",
        "publisher": "Ace",
        "cover_url": None,
        "source": "open_library",
        "created_by_user_id": None,
        "work_external_key": "openlibrary:/works/OL893415W",
    }
    work_row = {
        "id": 10,
        "external_key": "openlibrary:/works/OL893415W",
        "match_key": "dune|frank herbert",
        "canonical_title": "Dune",
        "authors": ["Frank Herbert"],
        "genres": ["Science Fiction"],
        "first_publish_date": "1965-08-01",
        "literary_form": "novel",
    }
    other_work_row = {
        "id": 11,
        "external_key": None,
        "match_key": "dune|frank herbert",
        "canonical_title": "Dune",
        "authors": ["Brian Herbert"],
        "genres": ["Classics"],
        "first_publish_date": "1964",
        "literary_form": None,
    }
    user_book_row = {
        "user_book_id": 5,
        "user_id": "local",
        "status": "completed",
        "rating": None,
        "rereads": 2,
        "notes": "Updated note",
        "read_date": "2025-08-01",
        **book_row,
    }
    ranking_row = {
        "work_id": 10,
        "external_key": "openlibrary:/works/OL893415W",
        "match_key": "dune|frank herbert",
        "canonical_title": "Dune",
        "authors": ["Frank Herbert"],
        "genres": ["Science Fiction"],
        "first_publish_date": "1965-08-01",
        "literary_form": "novel",
        "edition_count": 1,
        "tracked_editions": 1,
        "best_rating": 5,
        "average_rating": 5.0,
        "total_rereads": 2,
        "tracked_isbns": DUNE_ISBN13,
    }

    conn = FakePostgresConnection(
        responses=[
            FakePostgresCursor(fetchone_result=book_row),  # get_book_by_id
            FakePostgresCursor(fetchone_result=book_row),  # get_book_by_isbn
            FakePostgresCursor(fetchall_result=[book_row]),  # search_by_title
            FakePostgresCursor(fetchone_result=work_row),  # get_work_by_id
            FakePostgresCursor(fetchone_result=work_row),  # get_work_for_isbn
            FakePostgresCursor(fetchall_result=[work_row]),  # list_works
            FakePostgresCursor(fetchone_result={"total": 1}),  # query_works count
            FakePostgresCursor(fetchall_result=[work_row]),  # query_works select
            FakePostgresCursor(fetchall_result=[book_row]),  # get_work_editions
            FakePostgresCursor(),  # _ensure_user for add_user_book
            FakePostgresCursor(fetchone_result={"id": 8}),  # add_user_book
            FakePostgresCursor(fetchone_result=user_book_row),  # get_user_book_by_isbn
            FakePostgresCursor(fetchall_result=[user_book_row]),  # list_user_books
            FakePostgresCursor(rowcount=1),  # update_user_book UPDATE
            FakePostgresCursor(fetchone_result=user_book_row),  # update_user_book reload
            FakePostgresCursor(rowcount=1),  # patch_user_book UPDATE
            FakePostgresCursor(fetchone_result=user_book_row),  # patch_user_book reload
            FakePostgresCursor(fetchone_result=user_book_row),  # patch_user_book empty no-op
            FakePostgresCursor(fetchall_result=[ranking_row]),  # list_user_work_rankings
            # link_edition_to_work
            FakePostgresCursor(
                fetchone_result={
                    "id": 1,
                    "work_id": 11,
                    "authors": ["Frank Herbert"],
                    "genres": ["Science Fiction"],
                    "publish_date": "1965",
                }
            ),
            FakePostgresCursor(fetchone_result=work_row),
            FakePostgresCursor(),  # UPDATE books_catalog SET work_id
            FakePostgresCursor(fetchone_result={"cnt": 0}),  # remaining count
            FakePostgresCursor(fetchone_result=other_work_row),  # old work select
            FakePostgresCursor(),  # DELETE FROM works
            FakePostgresCursor(),  # _enrich_work_row UPDATE
            # merge_works
            FakePostgresCursor(fetchone_result=other_work_row),
            FakePostgresCursor(fetchone_result=work_row),
            FakePostgresCursor(),  # UPDATE books_catalog
            FakePostgresCursor(),  # DELETE FROM works
            FakePostgresCursor(),  # _enrich_work_row
            FakePostgresCursor(fetchone_result=work_row),  # reload merged work
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    assert repo.get_book_by_id(0) is None
    assert repo.get_book_by_id(True) is None  # type: ignore[arg-type]
    assert repo.get_book_by_id(1) is not None
    assert repo.get_book_by_isbn("bad-isbn") is None
    assert repo.get_book_by_isbn(DUNE_ISBN13) is not None
    assert repo.search_by_title("   ") == []
    assert len(repo.search_by_title("Dune")) == 1
    assert repo.get_work_by_id(10) is not None
    assert repo.get_work_for_isbn("bad-isbn") is None
    assert repo.get_work_for_isbn(DUNE_ISBN13) is not None
    assert len(repo.list_works()) == 1
    works, works_total = repo.query_works(q="Dune", limit=10, offset=0)
    assert works_total == 1 and len(works) == 1
    assert len(repo.get_work_editions(10)) == 1
    assert repo.add_user_book("local", 1, status="reading") == 8
    assert repo.get_user_book_by_isbn("local", DUNE_ISBN13) is not None
    assert len(repo.list_user_books("local")) == 1
    assert repo.update_user_book("local", DUNE_ISBN13, status="completed") is not None

    patched = repo.patch_user_book("local", DUNE_ISBN13, rating=None, notes="Updated note")
    assert patched is not None
    patch_sql, patch_params = [
        (sql, params) for sql, params in conn.executed if "SET rating = %s, notes = %s" in sql
    ][0]
    assert "status = %s" not in patch_sql
    assert patch_params == (None, "Updated note", "local", DUNE_ISBN13)

    # Empty patch performs no UPDATE, just reads current record
    assert repo.patch_user_book("local", DUNE_ISBN13) is not None
    assert repo.patch_user_book("local", "invalid-isbn", rating=5) is None
    assert len(repo.list_user_work_rankings("local")) == 1

    repo.link_edition_to_work(DUNE_ISBN13, 10)
    merged = repo.merge_works(11, 10)
    assert merged.id == 10


def test_postgres_resolve_or_create_work_handles_concurrent_external_key_conflict() -> None:
    existing_work = {
        "id": 77,
        "external_key": "openlibrary:/works/OL893415W",
        "match_key": "dune|frank herbert",
        "canonical_title": "Dune",
        "authors": ["Frank Herbert"],
        "genres": ["Science Fiction"],
        "first_publish_date": "1965",
        "literary_form": None,
    }
    conn = FakePostgresConnection(
        responses=[
            FakePostgresCursor(fetchone_result=None),  # existing catalog check
            FakePostgresCursor(fetchone_result=None),  # work lookup by external_key
            FakePostgresCursor(fetchone_result=None),  # work lookup by match_key
            FakePostgresCursor(fetchone_result=None),  # INSERT ON CONFLICT DO NOTHING -> conflict
            FakePostgresCursor(fetchone_result=existing_work),  # re-select winner work
            FakePostgresCursor(),  # _enrich_work_row UPDATE
            FakePostgresCursor(),  # INSERT books_catalog
            FakePostgresCursor(fetchone_result={"id": 42}),  # SELECT id FROM books_catalog
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)
    book_id = repo.save_book(
        Book(
            isbn=DUNE_ISBN13,
            title="Dune",
            authors=["Frank Herbert"],
            work_id="/works/OL893415W",
        )
    )
    assert book_id == 42
    assert any("ON CONFLICT(external_key) DO NOTHING" in sql for sql, _ in conn.executed)


@pytest.mark.skipif(
    not os.getenv("TEST_POSTGRES_URL"),
    reason="Set TEST_POSTGRES_URL to run live PostgreSQL integration tests.",
)
def test_postgres_repository_live_roundtrip() -> None:
    import uuid

    dsn = os.environ["TEST_POSTGRES_URL"]
    uid = f"pg-live-{uuid.uuid4().hex[:12]}"
    with create_repository(dsn) as repo:
        assert isinstance(repo, PostgresBookRepository)
        user = repo.create_user_with_oauth(
            user_id=uid,
            email=f"{uid}@example.com",
            display_name="PG Live Reader",
            role="user",
            tier="free",
            provider="github",
            provider_user_id=f"gh-{uid}",
            provider_email=f"{uid}@example.com",
        )
        assert user.id == uid
        linked = repo.link_oauth_account(
            user_id=uid,
            provider="google",
            provider_user_id=f"gg-{uid}",
            provider_email=f"{uid}@example.com",
        )
        assert len(linked.oauth_accounts) == 2
        unlinked = repo.unlink_oauth_account(user_id=uid, provider="google")
        assert unlinked is not None and len(unlinked.oauth_accounts) == 1

        book_id = repo.save_book(
            Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                genres=["Science Fiction"],
                publish_date="1965-08-01",
                language="en",
                source="open_library",
            )
        )
        record_id = repo.save_user_book(uid, book_id, status="to_read", rating=9, rereads=1)
        patched = repo.patch_book_edition_by_record_id(
            uid,
            record_id,
            book_format="hardcover",
            literary_form="novel",
            genres=["Classics"],
            page_count=412,
            isolate_user_override=True,
        )
        assert patched is not None and patched.has_user_override is True

        rankings, rank_total = repo.query_user_work_rankings(uid, limit=10, offset=0)
        assert rank_total == 1
        assert rankings[0].work.literary_form == "novel"
        assert rankings[0].work.genres == ["Classics"]

        session_res = repo.add_reading_session(
            uid, record_id, session_date="2026-05-14", pages_read=40, current_page=40
        )
        assert session_res is not None
        assert session_res[1].status == "reading"

        items, total = repo.query_user_books(
            uid,
            genre="classics",
            min_rating=8,
            sort_by="rating",
            sort_dir="desc",
            limit=10,
            offset=0,
        )
        assert total == 1 and items[0].book.isbn == DUNE_ISBN13

        exported = repo.export_user_data(uid)
        assert exported is not None
        assert len(exported.books) == 1
        assert len(exported.books[0].sessions) == 1
        assert len(exported.edition_overrides) == 1

        saved_goal = repo.upsert_reading_goal(uid, 2026, target_books=12, target_pages=4000)
        assert saved_goal is not None and saved_goal.target_books == 12

        shelf = repo.create_shelf(uid, name="Owned", color="sage")
        assert shelf.slug == "owned"
        with_shelf = repo.set_user_book_shelves(uid, record_id, [shelf.id])
        assert with_shelf is not None and len(with_shelf.shelves) == 1

        lent_rec = repo.patch_user_book_by_id(
            uid, record_id, lent_to="Alex", lent_date="2026-05-15"
        )
        assert lent_rec is not None and lent_rec.lent_to == "Alex"
        by_shelf_lent, sl_total = repo.query_user_books(uid, shelf="owned", lent=True)
        assert sl_total == 1 and by_shelf_lent[0].id == record_id

        quote = repo.add_book_quote(
            uid, record_id, quote_text="Fear is the mind-killer.", page_number=19
        )
        assert quote is not None and quote.page_number == 19
        assert len(repo.list_book_quotes(uid, record_id) or []) == 1

        exported_with_goal = repo.export_user_data(uid)
        assert exported_with_goal is not None
        assert len(exported_with_goal.reading_goals) == 1
        assert len(exported_with_goal.shelves) == 1
        assert len(exported_with_goal.books[0].quotes) == 1
        assert repo.delete_user_account(uid) is True
        assert repo.get_user_by_id(uid) is None
        assert repo.list_reading_goals(uid) == []
        assert repo.list_shelves(uid) == []

        # Verify local password account lifecycle against live PostgreSQL.
        pw_uid = f"pg-pw-{uuid.uuid4().hex[:12]}"
        pw_username = f"reader_{uuid.uuid4().hex[:8]}"
        local_user = repo.create_user_with_password(
            user_id=pw_uid,
            username=pw_username,
            password_hash="$scrypt$test-hash-1",
            email=f"{pw_uid}@example.com",
            display_name="PG Local Reader",
            tier="self_hosted",
            auto_promote_first_admin=False,
        )
        assert local_user.username == pw_username
        assert local_user.has_password is True
        assert repo.get_user_by_username(pw_username.upper()) is not None
        auth_rec = repo.get_user_auth_record_by_identifier(pw_username)
        assert auth_rec is not None and auth_rec[1] == "$scrypt$test-hash-1"
        assert repo.get_user_password_hash(pw_uid) == "$scrypt$test-hash-1"
        updated_pw = repo.update_user_password(pw_uid, "$scrypt$test-hash-2")
        assert updated_pw is not None and updated_pw.token_version == 2
        assert repo.get_user_password_hash(pw_uid) == "$scrypt$test-hash-2"
        assert repo.delete_user_account(pw_uid) is True


def test_factory_memory_shortcut_and_unset_env_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.infrastructure.factory import resolve_database_url_from_env

    assert parse_database_url(":memory:").sqlite_path == ":memory:"
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert resolve_database_url_from_env() is None
    monkeypatch.setenv("DATABASE_URL", "   ")
    assert resolve_database_url_from_env() is None


def test_postgres_repository_validation_and_branch_edge_cases() -> None:
    with pytest.raises(ValueError, match="requires either a DSN or a connection"):
        PostgresBookRepository()

    work_row = {
        "id": 10,
        "external_key": "openlibrary:/works/OL893415W",
        "match_key": "dune|frank herbert",
        "canonical_title": "Dune",
        "authors": ["Frank Herbert"],
        "genres": ["Science Fiction"],
        "first_publish_date": "1965-08-01",
        "literary_form": "novel",
    }
    work_without_key = {
        **work_row,
        "id": 11,
        "external_key": None,
    }
    conn = FakePostgresConnection(
        responses=[
            # save_book existing catalog early return
            FakePostgresCursor(fetchone_result={"id": 5}),
            # save_book resolving existing work by external_key
            FakePostgresCursor(fetchone_result=None),
            FakePostgresCursor(fetchone_result=work_row),
            FakePostgresCursor(),  # _enrich_work_row
            FakePostgresCursor(),  # INSERT books_catalog
            FakePostgresCursor(fetchone_result={"id": 6}),
            # save_book resolving existing work by match_key
            FakePostgresCursor(fetchone_result=None),
            FakePostgresCursor(fetchone_result=None),  # external_key miss
            FakePostgresCursor(fetchone_result=work_without_key),  # match_key hit
            FakePostgresCursor(),  # _enrich_work_row
            FakePostgresCursor(),  # INSERT books_catalog
            FakePostgresCursor(fetchone_result={"id": 7}),
            # link_edition_to_work missing edition
            FakePostgresCursor(fetchone_result=None),
            # link_edition_to_work missing target work
            FakePostgresCursor(
                fetchone_result={
                    "id": 1,
                    "work_id": 10,
                    "authors": ["Frank Herbert"],
                    "genres": ["Science Fiction"],
                    "publish_date": "1965",
                }
            ),
            FakePostgresCursor(fetchone_result=None),
            # link_edition_to_work same-work no-op
            FakePostgresCursor(
                fetchone_result={
                    "id": 1,
                    "work_id": 10,
                    "authors": ["Frank Herbert"],
                    "genres": ["Science Fiction"],
                    "publish_date": "1965",
                }
            ),
            FakePostgresCursor(fetchone_result=work_row),
            # merge_works missing source
            FakePostgresCursor(fetchone_result=None),
            # merge_works missing target
            FakePostgresCursor(fetchone_result=work_row),
            FakePostgresCursor(fetchone_result=None),
            # merge_works self-merge
            FakePostgresCursor(fetchone_result=work_row),
            FakePostgresCursor(fetchone_result=work_row),
            # update_user_book missing row
            FakePostgresCursor(rowcount=0),
            # patch_user_book missing row
            FakePostgresCursor(rowcount=0),
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    with pytest.raises(ValueError, match="invalid ISBN"):
        repo.save_book(Book(isbn="bad-isbn", title="Invalid"))

    assert repo.save_book(Book(isbn=DUNE_ISBN13, title="Dune")) == 5
    assert (
        repo.save_book(
            Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                work_id="/works/OL893415W",
            )
        )
        == 6
    )
    assert (
        repo.save_book(
            Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                work_id="/works/OL893415W",
            )
        )
        == 7
    )

    with pytest.raises(ValueError, match="invalid ISBN"):
        repo.link_edition_to_work("bad-isbn", 10)
    with pytest.raises(ValueError, match="not found"):
        repo.link_edition_to_work(DUNE_ISBN13, 10)
    with pytest.raises(ValueError, match="not found"):
        repo.link_edition_to_work(DUNE_ISBN13, 999)
    repo.link_edition_to_work(DUNE_ISBN13, 10)  # same-work no-op

    with pytest.raises(ValueError, match="Work 999 not found"):
        repo.merge_works(999, 10)
    with pytest.raises(ValueError, match="Work 888 not found"):
        repo.merge_works(10, 888)
    assert repo.merge_works(10, 10).id == 10

    assert repo.get_user_book_by_isbn("local", "bad-isbn") is None
    assert repo.update_user_book("local", "bad-isbn", status="reading") is None
    assert repo.update_user_book("local", DUNE_ISBN13, status="reading") is None
    assert repo.patch_user_book("local", DUNE_ISBN13, rating=4) is None

    # Invalid literary_form raises ValueError without querying DB
    executed_before = len(conn.executed)
    with pytest.raises(ValueError, match="Invalid literary form"):
        repo.query_user_books("local", literary_form=",,,")
    assert len(conn.executed) == executed_before


def test_postgres_user_book_by_id_crud_and_isbn_q_search_contract() -> None:
    user_book_row = {
        "user_book_id": 12,
        "user_id": "local",
        "status": "reading",
        "rating": 8,
        "rereads": 0,
        "notes": "Great zine",
        "read_date": None,
        "isbn": None,
        "title": "Indie Zine",
        "authors": ["Local Author"],
        "genres": ["Other"],
        "publish_date": "2025",
        "literary_form": "essay",
        "format": "other",
        "page_count": 40,
        "duration_minutes": None,
        "language": "en",
        "publisher": None,
        "cover_url": None,
        "source": "manual",
        "created_by_user_id": "local",
        "work_external_key": None,
    }
    conn = FakePostgresConnection(
        responses=[
            FakePostgresCursor(fetchone_result=user_book_row),  # get_user_book_by_id
            FakePostgresCursor(rowcount=1),  # update_user_book_by_id UPDATE
            FakePostgresCursor(fetchone_result=user_book_row),  # update_user_book_by_id reload
            FakePostgresCursor(rowcount=1),  # patch_user_book_by_id UPDATE
            FakePostgresCursor(fetchone_result=user_book_row),  # patch_user_book_by_id reload
            FakePostgresCursor(fetchone_result=user_book_row),  # patch_user_book_by_id empty
            FakePostgresCursor(
                fetchone_result={
                    "book_id": 50,
                    "isbn": None,
                    "work_id": 9,
                    "created_by_user_id": "local",
                }
            ),  # delete_user_book_by_id target lookup
            FakePostgresCursor(rowcount=1),  # DELETE FROM user_books
            FakePostgresCursor(rowcount=0),  # DELETE FROM user_book_overrides
            FakePostgresCursor(rowcount=1),  # DELETE private books_catalog
            FakePostgresCursor(rowcount=1),  # DELETE orphaned works
            FakePostgresCursor(fetchone_result={"total": 1}),  # q exact ISBN count
            FakePostgresCursor(fetchall_result=[user_book_row]),  # q exact ISBN select
            FakePostgresCursor(fetchone_result={"total": 1}),  # q prefix ISBN count
            FakePostgresCursor(fetchall_result=[user_book_row]),  # q prefix ISBN select
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    assert repo.get_user_book_by_id("local", 0) is None
    assert repo.update_user_book_by_id("local", -1, status="reading") is None
    assert repo.patch_user_book_by_id("local", 0, rating=5) is None
    assert repo.delete_user_book_by_id("local", 0) is False

    fetched = repo.get_user_book_by_id("local", 12)
    assert fetched is not None
    assert fetched.id == 12
    assert fetched.book.isbn is None
    assert "user_books.user_id = %s AND user_books.id = %s" in conn.executed[0][0]
    assert conn.executed[0][1] == ("local", 12)

    assert repo.update_user_book_by_id("local", 12, status="reading", rating=8) is not None
    assert "WHERE user_id = %s" in conn.executed[1][0]
    assert "AND id = %s" in conn.executed[1][0]

    assert repo.patch_user_book_by_id("local", 12, rating=9) is not None
    assert "SET rating = %s" in conn.executed[3][0]
    assert conn.executed[3][1] == (9, "local", 12)

    assert repo.patch_user_book_by_id("local", 12) is not None
    assert repo.delete_user_book_by_id("local", 12) is True
    assert any(
        "DELETE FROM user_books" in sql and params == ("local", 12) for sql, params in conn.executed
    )
    assert any("DELETE FROM user_book_overrides" in sql for sql, _ in conn.executed)
    assert any("DELETE FROM books_catalog" in sql for sql, _ in conn.executed)

    # Valid ISBN-10 in q adds exact canonical ISBN-13 match
    before_exact = len(conn.executed)
    repo.query_user_books("local", q="0-441-17271-7")
    exact_sql, exact_params = conn.executed[before_exact]
    assert "books_catalog.isbn = %s" in exact_sql
    assert exact_params is not None
    assert DUNE_ISBN13 in exact_params

    # Digit prefix in q adds LIKE fragment match
    before_prefix = len(conn.executed)
    repo.query_user_books("local", q="978-0441")
    prefix_sql, prefix_params = conn.executed[before_prefix]
    assert "books_catalog.isbn LIKE %s ESCAPE '\\'" in prefix_sql
    assert prefix_params is not None
    assert "%9780441%" in prefix_params


def test_postgres_works_visibility_scoping_contract() -> None:
    work_row = {
        "id": 10,
        "external_key": "openlibrary:/works/OL893415W",
        "match_key": "dune|frank herbert",
        "canonical_title": "Dune",
        "authors": ["Frank Herbert"],
        "genres": ["Science Fiction"],
        "first_publish_date": "1965-08-01",
        "literary_form": "novel",
    }
    book_row = {
        "isbn": DUNE_ISBN13,
        "title": "Dune",
        "authors": ["Frank Herbert"],
        "genres": ["Science Fiction"],
        "publish_date": "1965-08-01",
        "literary_form": "novel",
        "format": "paperback",
        "page_count": 412,
        "duration_minutes": None,
        "language": "en",
        "publisher": "Ace",
        "cover_url": None,
        "source": "open_library",
        "created_by_user_id": None,
        "work_external_key": "openlibrary:/works/OL893415W",
    }
    ranking_row = {
        "work_id": 10,
        "external_key": "openlibrary:/works/OL893415W",
        "match_key": "dune|frank herbert",
        "canonical_title": "Dune",
        "authors": ["Frank Herbert"],
        "genres": ["Science Fiction"],
        "first_publish_date": "1965-08-01",
        "literary_form": "novel",
        "edition_count": 1,
        "tracked_editions": 1,
        "best_rating": 8,
        "average_rating": 8.0,
        "total_rereads": 0,
        "tracked_isbns": DUNE_ISBN13,
    }
    conn = FakePostgresConnection(
        responses=[
            FakePostgresCursor(fetchone_result={"total": 1}),  # query_works count
            FakePostgresCursor(fetchall_result=[work_row]),  # query_works select
            FakePostgresCursor(fetchall_result=[book_row]),  # get_work_editions
            FakePostgresCursor(fetchall_result=[ranking_row]),  # list_user_work_rankings
            FakePostgresCursor(fetchone_result={"total": 1}),  # query_user_work_rankings count
            FakePostgresCursor(fetchall_result=[ranking_row]),  # query_user_work_rankings select
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    works, total = repo.query_works(user_id="bob")
    assert total == 1
    assert len(works) == 1
    works_count_sql, works_count_params = conn.executed[0]
    assert "bc_vis.created_by_user_id IS NULL OR bc_vis.created_by_user_id = %s" in works_count_sql
    assert works_count_params == ("bob",)

    editions = repo.get_work_editions(10, user_id="bob")
    assert len(editions) == 1
    editions_sql, editions_params = conn.executed[2]
    assert "LEFT JOIN user_book_overrides ubo" in editions_sql
    assert (
        "books_catalog.created_by_user_id IS NULL OR books_catalog.created_by_user_id = %s"
        in editions_sql
    )
    assert editions_params == ("bob", 10, "bob")

    rankings = repo.list_user_work_rankings("bob")
    assert len(rankings) == 1
    list_rank_sql, list_rank_params = conn.executed[3]
    assert "bc_all.created_by_user_id IS NULL OR bc_all.created_by_user_id = %s" in list_rank_sql
    assert list_rank_params == ("bob", "bob")

    paged_rankings, rank_total = repo.query_user_work_rankings("bob", limit=5, offset=0)
    assert rank_total == 1
    assert len(paged_rankings) == 1
    paged_rank_sql, paged_rank_params = conn.executed[5]
    assert "bc_all.created_by_user_id IS NULL OR bc_all.created_by_user_id = %s" in paged_rank_sql
    assert paged_rank_params == ("bob", "bob", 5, 0)


def test_postgres_list_user_analytics_entries_contract() -> None:
    analytics_row = {
        "user_book_id": 7,
        "status": "completed",
        "rating": 9,
        "rereads": 1,
        "read_date": "2025-05-12",
        "work_id": 10,
        "work_title": "Dune",
        "work_authors": ["Frank Herbert"],
        "book_authors": ["Frank Herbert"],
        "work_genres": ["Science Fiction"],
        "book_genres": ["Science Fiction"],
        "work_literary_form": "novel",
        "book_format": "paperback",
        "page_count": 412,
        "duration_minutes": None,
        "language": "en",
    }
    conn = FakePostgresConnection(responses=[FakePostgresCursor(fetchall_result=[analytics_row])])
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    entries = repo.list_user_analytics_entries("alice")
    assert len(entries) == 1
    assert entries[0].record_id == 7
    assert entries[0].work_id == 10
    assert entries[0].work_title == "Dune"
    assert entries[0].work_authors == ["Frank Herbert"]
    assert entries[0].work_genres == ["Science Fiction"]
    assert entries[0].work_literary_form == "novel"
    assert entries[0].book_format == "paperback"
    assert entries[0].page_count == 412
    assert entries[0].rating == 9
    assert entries[0].rereads == 1
    sql, params = conn.executed[0]
    assert "WHERE user_books.user_id = %s" in sql
    assert params == ("alice",)


def test_postgres_patch_book_edition_by_record_id_contract() -> None:
    updated_user_book_row = {
        "user_book_id": 7,
        "user_id": "alice",
        "status": "completed",
        "rating": 9,
        "rereads": 0,
        "notes": None,
        "read_date": None,
        "isbn": DUNE_ISBN13,
        "title": "Dune",
        "authors": ["Frank Herbert"],
        "genres": ["Classics"],
        "publish_date": "1965",
        "literary_form": "novel",
        "format": "paperback",
        "page_count": 412,
        "duration_minutes": None,
        "language": "es",
        "publisher": "Debolsillo",
        "cover_url": "https://example.com/dune-es.jpg",
        "source": "open_library",
        "created_by_user_id": None,
        "work_external_key": "openlibrary:/works/OL893415W",
    }
    conn = FakePostgresConnection(
        responses=[
            FakePostgresCursor(fetchone_result={"book_id": 1, "work_id": 10}),  # owner check
            FakePostgresCursor(),  # UPDATE books_catalog
            FakePostgresCursor(),  # UPDATE works.literary_form
            FakePostgresCursor(fetchall_result=[{"genres": ["Classics"]}]),  # SELECT edition genres
            FakePostgresCursor(),  # UPDATE works.genres
            FakePostgresCursor(fetchone_result=updated_user_book_row),  # get_user_book_by_id
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    updated = repo.patch_book_edition_by_record_id(
        "alice",
        7,
        book_format="paperback",
        language="Spanish",
        page_count=412,
        publisher="Debolsillo",
        cover_url="https://example.com/dune-es.jpg",
        literary_form="novel",
        genres=["Classics"],
    )
    assert updated is not None
    assert updated.book.format == "paperback"
    assert updated.book.language == "es"
    assert updated.book.genres == ["Classics"]
    assert any("UPDATE books_catalog" in sql and "%s::jsonb" in sql for sql, _ in conn.executed)
    assert any("SET literary_form = %s" in sql for sql, _ in conn.executed)
    assert any("SET genres = %s::jsonb" in sql for sql, _ in conn.executed)


def test_postgres_reading_sessions_crud_contract() -> None:
    session_row = {
        "id": 15,
        "user_book_id": 7,
        "session_date": "2026-05-14",
        "pages_read": 45,
        "current_page": 145,
        "duration_minutes": 40,
        "current_chapter": "Chapter 6",
        "notes": "Steady progress",
        "created_at": "2026-05-14T20:00:00+00:00",
    }
    updated_user_book_row = {
        "user_book_id": 7,
        "user_id": "alice",
        "status": "reading",
        "rating": None,
        "rereads": 0,
        "notes": None,
        "read_date": None,
        "isbn": DUNE_ISBN13,
        "title": "Dune",
        "authors": ["Frank Herbert"],
        "genres": ["Science Fiction"],
        "publish_date": "1965",
        "literary_form": "novel",
        "format": "paperback",
        "page_count": 400,
        "duration_minutes": None,
        "language": "en",
        "publisher": "Ace Books",
        "cover_url": None,
        "source": "open_library",
        "created_by_user_id": None,
        "work_external_key": "openlibrary:/works/OL893415W",
        "session_count": 1,
        "total_pages_logged": 45,
        "total_minutes_logged": 40,
        "latest_page": 145,
        "latest_chapter": "Chapter 6",
        "last_session_date": "2026-05-14",
    }
    conn = FakePostgresConnection(
        responses=[
            FakePostgresCursor(fetchone_result={"id": 7, "status": "to_read"}),  # owner check
            FakePostgresCursor(fetchone_result=session_row),  # INSERT reading_sessions RETURNING
            FakePostgresCursor(),  # UPDATE user_books status -> reading
            FakePostgresCursor(fetchone_result=updated_user_book_row),  # get_user_book_by_id
            FakePostgresCursor(fetchone_result=updated_user_book_row),  # list -> get_user_book
            FakePostgresCursor(fetchall_result=[session_row]),  # list -> SELECT sessions
            FakePostgresCursor(rowcount=1),  # DELETE reading_sessions
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    created = repo.add_reading_session(
        "alice",
        7,
        session_date="2026-05-14",
        pages_read=45,
        current_page=145,
        duration_minutes=40,
        current_chapter="Chapter 6",
        notes="Steady progress",
    )
    assert created is not None
    session, record = created
    assert session.id == 15
    assert session.pages_read == 45
    assert record.status == "reading"
    assert record.progress is not None
    assert record.progress.latest_page == 145
    assert record.progress.progress_percent == 36.2
    assert any(
        "INSERT INTO reading_sessions" in sql and "RETURNING" in sql for sql, _ in conn.executed
    )
    assert any("SET status = 'reading'" in sql for sql, _ in conn.executed)

    listed = repo.list_reading_sessions("alice", 7)
    assert listed is not None
    sessions, listed_record = listed
    assert len(sessions) == 1
    assert listed_record.id == 7

    assert repo.delete_reading_session("alice", 7, 15) is True
    delete_sql, delete_params = conn.executed[-1]
    assert "DELETE FROM reading_sessions" in delete_sql
    assert delete_params == (15, 7, "alice")


def test_postgres_list_user_analytics_sessions_contract() -> None:
    session_row = {
        "session_id": 22,
        "user_book_id": 7,
        "session_date": "2026-05-14",
        "pages_read": 32,
        "current_page": 180,
        "duration_minutes": 45,
        "current_chapter": "Chapter 9",
    }
    conn = FakePostgresConnection(responses=[FakePostgresCursor(fetchall_result=[session_row])])
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    sessions = repo.list_user_analytics_sessions("alice")
    assert len(sessions) == 1
    assert sessions[0].session_id == 22
    assert sessions[0].user_book_id == 7
    assert sessions[0].session_date == "2026-05-14"
    assert sessions[0].pages_read == 32
    assert sessions[0].current_page == 180
    assert sessions[0].duration_minutes == 45
    assert sessions[0].current_chapter == "Chapter 9"
    sql, params = conn.executed[-1]
    assert "FROM reading_sessions" in sql
    assert "WHERE user_books.user_id = %s" in sql
    assert params == ("alice",)


def test_postgres_cloud_overrides_and_gdpr_repository_contracts() -> None:
    user_row = {
        "id": "u-pg",
        "email": "reader@example.com",
        "display_name": "Updated Name",
        "password_hash": None,
        "role": "user",
        "tier": "pro",
        "created_at": "2026-12-15T12:00:00+00:00",
    }
    book_row = {
        "user_book_id": 11,
        "user_id": "u-pg",
        "status": "reading",
        "rating": 9,
        "rereads": 0,
        "notes": None,
        "read_date": None,
        "isbn": DUNE_ISBN13,
        "title": "Dune",
        "authors": ["Frank Herbert"],
        "genres": ["Science Fiction"],
        "publish_date": "1965",
        "literary_form": "novel",
        "format": "hardcover",
        "page_count": 412,
        "duration_minutes": None,
        "language": "en",
        "publisher": "Ace Books",
        "cover_url": None,
        "source": "open_library",
        "created_by_user_id": None,
        "work_external_key": "/works/OL893415W",
        "has_user_override": True,
        "session_count": 0,
    }
    override_row = {
        "user_id": "u-pg",
        "book_id": 42,
        "format": "hardcover",
        "language": "en",
        "page_count": 412,
        "duration_minutes": None,
        "publisher": None,
        "publish_date": None,
        "cover_url": None,
        "literary_form": "novel",
        "genres": ["Science Fiction"],
        "updated_at": "2026-12-15T12:00:00+00:00",
    }
    conn = FakePostgresConnection(
        responses=[
            # 1. patch_book_edition_by_record_id(..., isolate_user_override=True)
            FakePostgresCursor(
                fetchone_result={
                    "book_id": 42,
                    "work_id": 10,
                    "isbn": DUNE_ISBN13,
                    "created_by_user_id": None,
                    "format": None,
                    "language": None,
                    "page_count": None,
                    "duration_minutes": None,
                    "publisher": "Ace Books",
                    "publish_date": "1965",
                    "cover_url": None,
                    "literary_form": None,
                    "genres": ["Fiction"],
                }
            ),
            FakePostgresCursor(fetchone_result=None),  # existing override
            FakePostgresCursor(rowcount=1),  # UPSERT user_book_overrides
            FakePostgresCursor(fetchone_result=book_row),  # reload get_user_book_by_id
            # 2. count_user_books
            FakePostgresCursor(fetchone_result={"total": 3}),
            # 3. update_user_tier
            FakePostgresCursor(rowcount=1),
            FakePostgresCursor(fetchone_result=user_row),
            FakePostgresCursor(fetchall_result=[]),
            # 4. update_user_profile
            FakePostgresCursor(rowcount=1),
            FakePostgresCursor(fetchone_result=user_row),
            FakePostgresCursor(fetchall_result=[]),
            # 5. export_user_data
            FakePostgresCursor(fetchone_result=user_row),
            FakePostgresCursor(fetchall_result=[]),
            FakePostgresCursor(fetchall_result=[book_row]),
            FakePostgresCursor(fetchall_result=[]),
            FakePostgresCursor(fetchall_result=[override_row]),
            FakePostgresCursor(fetchall_result=[]),  # reading_goals
            FakePostgresCursor(fetchall_result=[]),  # user_shelves
            FakePostgresCursor(fetchall_result=[]),  # book_quotes
            # 6. delete_user_account
            FakePostgresCursor(fetchone_result={"id": "u-pg"}),
            FakePostgresCursor(fetchall_result=[{"id": 99, "work_id": 77}]),
            FakePostgresCursor(rowcount=1),  # DELETE FROM users
            FakePostgresCursor(rowcount=1),  # DELETE private manual book
            FakePostgresCursor(rowcount=1),  # DELETE orphaned work
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    patched = repo.patch_book_edition_by_record_id(
        "u-pg",
        11,
        book_format="hardcover",
        page_count=412,
        isolate_user_override=True,
    )
    assert patched is not None
    assert patched.has_user_override is True
    assert any("INSERT INTO user_book_overrides" in sql for sql, _ in conn.executed)

    assert repo.count_user_books("u-pg") == 3
    tier_user = repo.update_user_tier("u-pg", "pro")
    assert tier_user is not None and tier_user.tier == "pro"
    prof_user = repo.update_user_profile("u-pg", display_name="Updated Name")
    assert prof_user is not None and prof_user.display_name == "Updated Name"

    exported = repo.export_user_data("u-pg")
    assert exported is not None
    assert len(exported.books) == 1
    assert len(exported.edition_overrides) == 1

    assert repo.delete_user_account("u-pg") is True
    assert any("DELETE FROM users WHERE id = %s" in sql for sql, _ in conn.executed)
    assert any("DELETE FROM books_catalog" in sql for sql, _ in conn.executed)
    assert any("DELETE FROM works" in sql for sql, _ in conn.executed)


def test_postgres_oauth_consensus_override_reset_and_init_hardening_contracts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.errors import LastAuthMethodError
    from src.infrastructure import postgres as pg_module

    user_row = {
        "id": "u-oauth",
        "email": "oauth@example.com",
        "display_name": "OAuth User",
        "password_hash": None,
        "role": "user",
        "tier": "free",
        "created_at": "2026-12-15T12:00:00+00:00",
    }
    gh_row = {
        "provider": "github",
        "provider_user_id": "gh-1",
        "provider_email": "oauth@example.com",
        "created_at": "2026-12-15T12:00:00+00:00",
    }
    gg_row = {
        "provider": "google",
        "provider_user_id": "gg-1",
        "provider_email": "oauth@example.com",
        "created_at": "2026-12-15T12:00:00+00:00",
    }
    book_row = {
        "user_book_id": 11,
        "user_id": "u-oauth",
        "status": "reading",
        "rating": 9,
        "rereads": 0,
        "notes": None,
        "read_date": None,
        "isbn": DUNE_ISBN13,
        "title": "Dune",
        "authors": ["Frank Herbert"],
        "genres": ["Science Fiction"],
        "publish_date": "1965",
        "literary_form": "novel",
        "format": "hardcover",
        "page_count": 412,
        "duration_minutes": None,
        "language": "en",
        "publisher": "Ace",
        "cover_url": None,
        "source": "open_library",
        "created_by_user_id": None,
        "work_external_key": "/works/OL893415W",
        "has_user_override": False,
        "session_count": 0,
    }
    override_row = {
        "user_id": "u-other",
        "book_id": 42,
        "format": "hardcover",
        "language": "en",
        "page_count": 412,
        "duration_minutes": None,
        "publisher": None,
        "publish_date": None,
        "cover_url": None,
        "literary_form": "novel",
        "genres": ["Science Fiction"],
        "updated_at": "2026-12-15T12:00:00+00:00",
    }

    conn = FakePostgresConnection(
        responses=[
            # get_user_by_id
            FakePostgresCursor(fetchone_result=user_row),
            FakePostgresCursor(fetchall_result=[gh_row]),
            # get_user_by_email
            FakePostgresCursor(fetchone_result=user_row),
            FakePostgresCursor(fetchall_result=[gh_row]),
            # get_user_by_oauth
            FakePostgresCursor(fetchone_result={"user_id": "u-oauth"}),
            FakePostgresCursor(fetchone_result=user_row),
            FakePostgresCursor(fetchall_result=[gh_row]),
            # create_user_with_oauth
            FakePostgresCursor(fetchone_result=None),
            FakePostgresCursor(fetchone_result=None),
            FakePostgresCursor(),  # INSERT users
            FakePostgresCursor(),  # INSERT user_oauth_accounts
            FakePostgresCursor(fetchone_result=user_row),
            FakePostgresCursor(fetchall_result=[gh_row]),
            # sync_oauth_login
            FakePostgresCursor(fetchone_result=user_row),
            FakePostgresCursor(),  # UPDATE provider_email
            FakePostgresCursor(),  # UPDATE users
            FakePostgresCursor(fetchone_result={**user_row, "role": "admin"}),
            FakePostgresCursor(fetchall_result=[gh_row]),
            # link_oauth_account
            FakePostgresCursor(fetchone_result={"id": "u-oauth"}),
            FakePostgresCursor(fetchone_result=None),
            FakePostgresCursor(fetchone_result=None),
            FakePostgresCursor(),  # INSERT google
            FakePostgresCursor(fetchone_result=user_row),
            FakePostgresCursor(fetchall_result=[gh_row, gg_row]),
            # unlink_oauth_account (success with 2 methods)
            FakePostgresCursor(fetchone_result={"id": "u-oauth", "password_hash": None}),
            FakePostgresCursor(fetchall_result=[{"provider": "github"}, {"provider": "google"}]),
            FakePostgresCursor(),  # DELETE google
            FakePostgresCursor(fetchone_result=user_row),
            FakePostgresCursor(fetchall_result=[gh_row]),
            # unlink_oauth_account (blocked as last method)
            FakePostgresCursor(fetchone_result={"id": "u-oauth", "password_hash": None}),
            FakePostgresCursor(fetchall_result=[{"provider": "github"}]),
            # update_user_role
            FakePostgresCursor(rowcount=1),
            FakePostgresCursor(fetchone_result={**user_row, "role": "admin"}),
            FakePostgresCursor(fetchall_result=[gh_row]),
            # increment_user_token_version
            FakePostgresCursor(rowcount=1),
            FakePostgresCursor(fetchone_result={**user_row, "token_version": 2}),
            FakePostgresCursor(fetchall_result=[gh_row]),
            # delete_user_book_override_by_record_id
            FakePostgresCursor(fetchone_result={"book_id": 42}),
            FakePostgresCursor(rowcount=1),
            FakePostgresCursor(fetchone_result=book_row),
            # get_edition_consensus_inputs
            FakePostgresCursor(
                fetchone_result={"book_id": 42, "isbn": DUNE_ISBN13, "created_by_user_id": None}
            ),
            FakePostgresCursor(fetchone_result=book_row),
            FakePostgresCursor(fetchall_result=[override_row]),
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    assert repo.get_user_by_id("u-oauth") is not None
    assert repo.get_user_by_email("oauth@example.com") is not None
    assert repo.get_user_by_oauth("github", "gh-1") is not None
    created = repo.create_user_with_oauth(
        user_id="u-oauth",
        email="oauth@example.com",
        display_name="OAuth User",
        provider="github",
        provider_user_id="gh-1",
    )
    assert created.id == "u-oauth"
    synced = repo.sync_oauth_login(
        user_id="u-oauth",
        provider="github",
        provider_user_id="gh-1",
        email="oauth@example.com",
        promote_to_admin=True,
    )
    assert synced.role == "admin"
    linked = repo.link_oauth_account(user_id="u-oauth", provider="google", provider_user_id="gg-1")
    assert len(linked.oauth_accounts) == 2
    unlinked = repo.unlink_oauth_account(user_id="u-oauth", provider="google")
    assert unlinked is not None and len(unlinked.oauth_accounts) == 1
    with pytest.raises(LastAuthMethodError):
        repo.unlink_oauth_account(user_id="u-oauth", provider="github")

    role_user = repo.update_user_role("u-oauth", "admin")
    assert role_user is not None and role_user.role == "admin"
    assert repo.update_user_tier("   ", "pro") is None

    bumped_user = repo.increment_user_token_version("u-oauth")
    assert bumped_user is not None and bumped_user.token_version == 2
    assert repo.increment_user_token_version("   ") is None

    reset = repo.delete_user_book_override_by_record_id("u-oauth", 11)
    assert reset is not None and reset.has_user_override is False
    consensus_inputs = repo.get_edition_consensus_inputs("u-oauth", 11)
    assert consensus_inputs is not None and len(consensus_inputs[1]) == 1

    # Verify connection is closed cleanly if schema initialization raises.
    pg_module._reset_initialized_dsns()
    leaked_conn = FakePostgresConnection()

    def failing_execute(_sql: str, _params: Any = None) -> FakePostgresCursor:
        raise RuntimeError("DDL boom")

    leaked_conn.execute = failing_execute  # type: ignore[method-assign]
    monkeypatch.setattr(
        pg_module,
        "psycopg",
        SimpleNamespace(connect=lambda *_a, **_kw: leaked_conn),
    )
    try:
        with pytest.raises(RuntimeError, match="DDL boom"):
            PostgresBookRepository("postgresql://u:p@db.example.com:5432/faildb")
        assert leaked_conn.closed is True
    finally:
        pg_module._reset_initialized_dsns()

    # Missing/blocked psycopg/libpq raises ConfigurationError only when Postgres is requested.
    monkeypatch.setattr(pg_module, "psycopg", None)
    with pytest.raises(ConfigurationError, match="PostgreSQL support requires"):
        PostgresBookRepository("postgresql://u:p@db.example.com:5432/books")


def test_postgres_local_password_user_methods_contract() -> None:
    from src.core.errors import EmailAlreadyExistsError, UsernameAlreadyExistsError

    pw_user_row = {
        "id": "u-local-1",
        "email": "local@example.com",
        "username": "reader",
        "display_name": "Alex Reader",
        "password_hash": "$argon2id$stub-hash",
        "role": "admin",
        "tier": "self_hosted",
        "token_version": 1,
        "created_at": "2026-12-17T12:00:00+00:00",
    }
    conn = FakePostgresConnection(
        responses=[
            # get_user_by_username
            FakePostgresCursor(fetchone_result=pw_user_row),
            FakePostgresCursor(fetchall_result=[]),
            # get_user_auth_record_by_identifier
            FakePostgresCursor(fetchone_result=pw_user_row),
            FakePostgresCursor(fetchall_result=[]),
            # get_user_password_hash
            FakePostgresCursor(fetchone_result={"password_hash": "$argon2id$stub-hash"}),
            # create_user_with_password (first admin auto-promotion)
            FakePostgresCursor(),  # pg_advisory_xact_lock
            FakePostgresCursor(fetchone_result=None),  # existing username
            FakePostgresCursor(fetchone_result=None),  # existing email
            FakePostgresCursor(fetchone_result=None),  # has_existing_auth_user -> False => admin
            FakePostgresCursor(),  # INSERT users
            FakePostgresCursor(fetchone_result=pw_user_row),  # get_user_by_id
            FakePostgresCursor(fetchall_result=[]),
            # create_user_with_password (username conflict)
            FakePostgresCursor(),  # pg_advisory_xact_lock
            FakePostgresCursor(fetchone_result={"id": "u-local-1"}),
            # create_user_with_password (email conflict)
            FakePostgresCursor(),  # pg_advisory_xact_lock
            FakePostgresCursor(fetchone_result=None),
            FakePostgresCursor(fetchone_result={"id": "u-local-1"}),
            # update_user_password (bump_token_version=True)
            FakePostgresCursor(rowcount=1),
            FakePostgresCursor(fetchone_result={**pw_user_row, "token_version": 2}),
            FakePostgresCursor(fetchall_result=[]),
            # update_user_password (bump_token_version=False)
            FakePostgresCursor(rowcount=1),
            FakePostgresCursor(fetchone_result={**pw_user_row, "token_version": 2}),
            FakePostgresCursor(fetchall_result=[]),
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    assert repo.get_user_by_username("bad!") is None
    by_username = repo.get_user_by_username("READER")
    assert by_username is not None and by_username.username == "reader"

    assert repo.get_user_auth_record_by_identifier("   ") is None
    auth_rec = repo.get_user_auth_record_by_identifier("reader")
    assert auth_rec is not None
    assert auth_rec[0].id == "u-local-1"
    assert auth_rec[1] == "$argon2id$stub-hash"

    assert repo.get_user_password_hash("   ") is None
    assert repo.get_user_password_hash("u-local-1") == "$argon2id$stub-hash"

    created = repo.create_user_with_password(
        user_id="u-local-1",
        username="Reader",
        password_hash="$argon2id$stub-hash",
        email="local@example.com",
        display_name="Alex Reader",
    )
    assert created.role == "admin"
    assert created.username == "reader"
    assert any("pg_advisory_xact_lock" in sql for sql, _ in conn.executed)

    with pytest.raises(UsernameAlreadyExistsError):
        repo.create_user_with_password(
            user_id="u-local-2",
            username="reader",
            password_hash="$argon2id$stub-hash",
        )

    with pytest.raises(EmailAlreadyExistsError):
        repo.create_user_with_password(
            user_id="u-local-2",
            username="other_user",
            password_hash="$argon2id$stub-hash",
            email="local@example.com",
        )

    bumped = repo.update_user_password("u-local-1", "$argon2id$new-hash", bump_token_version=True)
    assert bumped is not None and bumped.token_version == 2
    assert any("token_version = token_version + 1" in sql for sql, _ in conn.executed)

    rehashed = repo.update_user_password("u-local-1", "$argon2id$rehash", bump_token_version=False)
    assert rehashed is not None
    assert repo.update_user_password("   ", "$argon2id$new") is None


def test_postgres_add_reading_sessions_bulk_contract() -> None:
    conn = FakePostgresConnection(
        responses=[
            FakePostgresCursor(fetchone_result={"id": 12, "status": "to_read"}),
            FakePostgresCursor(fetchone_result=None),  # missing record
            FakePostgresCursor(fetchone_result={"id": 12, "status": "to_read"}),
            FakePostgresCursor(),  # promote UPDATE
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    # Empty or invalid ID returns 0 without querying DB
    assert repo.add_reading_sessions_bulk("u1", 12, []) == 0
    assert (
        repo.add_reading_sessions_bulk("u1", 0, [{"session_date": "2026-01-01", "pages_read": 5}])
        == 0
    )

    inserted = repo.add_reading_sessions_bulk(
        "u1",
        12,
        [
            {"session_date": "2026-01-01", "pages_read": 20, "current_page": 20},
            {"session_date": "2026-01-02", "pages_read": 30, "current_page": 50},
        ],
        promote_to_read=False,
    )
    assert inserted == 2
    assert conn.transactions_started == 1
    assert len(conn.executed_many) == 1
    bulk_sql, bulk_params = conn.executed_many[0]
    assert "INSERT INTO reading_sessions" in bulk_sql
    assert len(bulk_params) == 2
    assert bulk_params[0][0] == 12
    # promote_to_read=False must not run UPDATE user_books
    assert not any("UPDATE user_books SET status = 'reading'" in sql for sql, _ in conn.executed)

    # Missing record returns 0
    assert (
        repo.add_reading_sessions_bulk(
            "u1", 999, [{"session_date": "2026-01-03", "pages_read": 10}]
        )
        == 0
    )

    # promote_to_read=True promotes to_read -> reading
    promoted = repo.add_reading_sessions_bulk(
        "u1",
        12,
        [{"session_date": "2026-01-04", "pages_read": 10}],
        promote_to_read=True,
    )
    assert promoted == 1
    assert any("UPDATE user_books SET status = 'reading'" in sql for sql, _ in conn.executed)


def test_postgres_reading_goals_contract() -> None:
    goal_row = {
        "user_id": "u-pg",
        "year": 2026,
        "target_books": 24,
        "target_pages": 8000,
        "target_listening_minutes": 600,
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }
    conn = FakePostgresConnection(
        responses=[
            FakePostgresCursor(fetchall_result=[goal_row]),  # list_reading_goals
            FakePostgresCursor(fetchone_result=goal_row),  # get_reading_goal
            FakePostgresCursor(),  # _ensure_user for upsert
            FakePostgresCursor(),  # INSERT ON CONFLICT upsert
            FakePostgresCursor(fetchone_result=goal_row),  # reload after upsert
            FakePostgresCursor(),  # DELETE when clearing all targets
            FakePostgresCursor(rowcount=1),  # delete_reading_goal found
            FakePostgresCursor(rowcount=0),  # delete_reading_goal missing
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    listed = repo.list_reading_goals("u-pg")
    assert len(listed) == 1 and listed[0].year == 2026
    assert repo.get_reading_goal("u-pg", 2026) is not None

    upserted = repo.upsert_reading_goal(
        "u-pg",
        2026,
        target_books=24,
        target_pages=8000,
        target_listening_minutes=600,
    )
    assert upserted is not None and upserted.target_pages == 8000
    assert any("ON CONFLICT(user_id, year) DO UPDATE" in sql for sql, _ in conn.executed)

    assert (
        repo.upsert_reading_goal(
            "u-pg",
            2026,
            target_books=None,
            target_pages=None,
            target_listening_minutes=None,
        )
        is None
    )
    assert repo.delete_reading_goal("u-pg", 2026) is True
    assert repo.delete_reading_goal("u-pg", 2026) is False


def test_postgres_shelves_lending_and_quotes_contract() -> None:
    shelf_row = {
        "id": 7,
        "user_id": "u-pg",
        "name": "Owned",
        "slug": "owned",
        "color": "sage",
        "created_at": "2026-04-01T00:00:00+00:00",
        "book_count": 1,
    }
    quote_row = {
        "id": 31,
        "user_book_id": 11,
        "quote_text": "Fear is the mind-killer.",
        "page_number": 19,
        "chapter": "Ch. 1",
        "note": "Classic",
        "created_at": "2026-04-01T00:00:00+00:00",
    }
    book_row = {
        "user_book_id": 11,
        "user_id": "u-pg",
        "status": "reading",
        "rating": 9,
        "rereads": 0,
        "notes": None,
        "read_date": None,
        "lent_to": "Alex",
        "lent_date": "2026-04-01",
        "shelves_json": [shelf_row],
        "isbn": DUNE_ISBN13,
        "title": "Dune",
        "authors": ["Frank Herbert"],
        "genres": ["Science Fiction"],
        "publish_date": "1965",
        "literary_form": "novel",
        "format": "paperback",
        "page_count": 412,
        "duration_minutes": None,
        "language": "en",
        "publisher": "Ace",
        "cover_url": None,
        "source": "open_library",
        "created_by_user_id": None,
        "work_external_key": "/works/OL893415W",
        "has_user_override": False,
        "session_count": 0,
    }
    conn = FakePostgresConnection(
        responses=[
            # list_shelves
            FakePostgresCursor(fetchall_result=[shelf_row]),
            # create_shelf
            FakePostgresCursor(),  # _ensure_user
            FakePostgresCursor(fetchone_result={"cnt": 0}),
            FakePostgresCursor(fetchone_result={**shelf_row, "book_count": 0}),
            # update_shelf
            FakePostgresCursor(fetchone_result={"id": 7}),
            FakePostgresCursor(),  # UPDATE
            FakePostgresCursor(
                fetchone_result={**shelf_row, "name": "Physical", "slug": "physical"}
            ),
            # set_user_book_shelves
            FakePostgresCursor(fetchone_result={"id": 11}),  # owner check
            FakePostgresCursor(fetchall_result=[{"id": 7}]),  # owned shelf check
            FakePostgresCursor(),  # DELETE existing links
            FakePostgresCursor(fetchone_result=book_row),  # reload get_user_book_by_id
            # query_user_books with shelf & lent filters
            FakePostgresCursor(fetchone_result={"total": 1}),
            FakePostgresCursor(fetchall_result=[book_row]),
            # list_book_quotes
            FakePostgresCursor(fetchone_result={"id": 11}),
            FakePostgresCursor(fetchall_result=[quote_row]),
            # add_book_quote
            FakePostgresCursor(fetchone_result={"id": 11}),
            FakePostgresCursor(fetchone_result=quote_row),
            # add_book_quotes_bulk
            FakePostgresCursor(fetchone_result={"id": 11}),
            # delete_book_quote
            FakePostgresCursor(rowcount=1),
            # delete_shelf
            FakePostgresCursor(rowcount=1),
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    assert len(repo.list_shelves("u-pg")) == 1
    created = repo.create_shelf("u-pg", name="Owned", color="sage")
    assert created.slug == "owned"
    renamed = repo.update_shelf("u-pg", 7, name="Physical", color="plum")
    assert renamed is not None and renamed.slug == "physical"

    assigned = repo.set_user_book_shelves("u-pg", 11, [7])
    assert assigned is not None and len(assigned.shelves) == 1
    assert any("INSERT INTO user_book_shelves" in sql for sql, _ in conn.executed_many)

    items, total = repo.query_user_books("u-pg", shelf="owned", lent=True)
    assert total == 1 and items[0].lent_to == "Alex"
    assert any("user_books.lent_to IS NOT NULL" in sql for sql, _ in conn.executed)
    assert any("FROM user_book_shelves ubs" in sql for sql, _ in conn.executed)

    quotes = repo.list_book_quotes("u-pg", 11)
    assert quotes is not None and len(quotes) == 1
    added_quote = repo.add_book_quote(
        "u-pg", 11, quote_text="Fear is the mind-killer.", page_number=19
    )
    assert added_quote is not None and added_quote.id == 31
    assert repo.add_book_quotes_bulk("u-pg", 11, [{"quote_text": "Walk without rhythm."}]) == 1
    assert any("INSERT INTO book_quotes" in sql for sql, _ in conn.executed_many)
    assert repo.delete_book_quote("u-pg", 11, 31) is True
    assert repo.delete_shelf("u-pg", 7) is True
