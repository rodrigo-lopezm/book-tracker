from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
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
        self._responses = list(responses or [])
        self.transactions_started = 0
        self.closed = False

    @contextmanager
    def transaction(self) -> Iterator[None]:
        self.transactions_started += 1
        yield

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
    conn = FakePostgresConnection()
    with PostgresBookRepository(connection=conn, initialize_schema=True) as repo:
        assert conn.transactions_started == 1
        assert len(conn.executed) == 11
        ddl = "\n".join(sql for sql, _ in conn.executed)
        assert "CREATE TABLE IF NOT EXISTS works" in ddl
        assert "CREATE TABLE IF NOT EXISTS books_catalog" in ddl
        assert "ALTER TABLE books_catalog ADD COLUMN IF NOT EXISTS literary_form TEXT" in ddl
        assert "ALTER TABLE books_catalog ADD COLUMN IF NOT EXISTS format TEXT" in ddl
        assert "CREATE TABLE IF NOT EXISTS user_books" in ddl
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
            literary_form="  Novel  ",
            format="hardcover",  # type: ignore[arg-type]
            language="en-US",
            publisher="Ace Books",
        )
    )
    assert book_id == 42
    assert conn.transactions_started == 1
    assert any("RETURNING id" in sql for sql, _ in conn.executed)
    assert any("ON CONFLICT(isbn) DO NOTHING" in sql for sql, _ in conn.executed)
    # Canonical ISBN-13, literary_form, format, and normalized language passed as parameters
    insert_book_sql, insert_book_params = conn.executed[4]
    assert "%s::jsonb" in insert_book_sql
    assert insert_book_params is not None
    assert insert_book_params[0] == DUNE_ISBN13
    assert insert_book_params[1] == 11
    assert insert_book_params[6] == "Novel"
    assert insert_book_params[7] == "Hardcover"
    assert insert_book_params[8] == "en"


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
        "literary_form": "Novel",
        "format": "Hardcover",
        "language": "en",
        "publisher": "Ace",
        "cover_url": None,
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
        literary_form="novel",
        book_format="hardcover",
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
    assert items[0].book.literary_form == "Novel"
    assert items[0].book.format == "Hardcover"
    assert items[0].rating == 5

    count_sql, count_params = conn.executed[0]
    select_sql, select_params = conn.executed[1]
    assert "ILIKE %s ESCAPE '\\'" in count_sql
    assert "jsonb_array_elements_text(books_catalog.genres)" in count_sql
    assert "LOWER(books_catalog.literary_form) = LOWER(%s)" in count_sql
    assert "books_catalog.format = %s" in count_sql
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
    assert "Hardcover" in count_params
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


def test_postgres_repository_works_rankings_and_crud_contract() -> None:
    ranking_row = {
        "work_id": 3,
        "external_key": "/works/OL1168083W",
        "match_key": "1984|george orwell",
        "canonical_title": "1984",
        "authors": ["George Orwell"],
        "genres": ["Classics", "Science Fiction"],
        "first_publish_date": "1949-06-08",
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
            FakePostgresCursor(fetchone_result={"id": 99}),  # save_user_book
            FakePostgresCursor(rowcount=1),  # delete_user_book
        ]
    )
    repo = PostgresBookRepository(connection=conn, initialize_schema=False)

    rankings, total = repo.query_user_work_rankings("local", limit=5, offset=0)
    assert total == 1
    assert len(rankings) == 1
    assert rankings[0].work.canonical_title == "1984"
    assert rankings[0].average_rating == 4.5
    assert rankings[0].isbns == sorted([DUNE_ISBN13, NINETEEN_EIGHTY_FOUR_ISBN13])
    assert "STRING_AGG" in conn.executed[1][0]
    assert "NULLS LAST" in conn.executed[1][0]

    record_id = repo.save_user_book("local", 42, status="completed", rating=5, rereads=1)
    assert record_id == 99
    assert "ON CONFLICT(user_id, book_id) DO UPDATE" in conn.executed[2][0]

    assert repo.delete_user_book("local", "0441172717") is True
    assert "DELETE FROM user_books" in conn.executed[3][0]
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

    monkeypatch.setattr(pg_module.psycopg, "connect", fake_connect)

    try:
        with PostgresBookRepository("postgresql://u:p@db.example.com:5432/books"):
            pass
        with PostgresBookRepository("postgresql://u:p@db.example.com:5432/books"):
            pass

        assert len(connect_calls) == 2
        assert connect_calls[0][1]["autocommit"] is True
        assert connect_calls[1][1]["autocommit"] is True
        # First repo initializes the 11 DDL statements; second reuses the per-DSN init marker.
        assert len(connections[0].executed) == 11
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
        "literary_form": "Novel",
        "format": "Paperback",
        "language": "en",
        "publisher": "Ace",
        "cover_url": None,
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
    }
    other_work_row = {
        "id": 11,
        "external_key": None,
        "match_key": "dune|frank herbert",
        "canonical_title": "Dune",
        "authors": ["Brian Herbert"],
        "genres": ["Classics"],
        "first_publish_date": "1964",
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
        "edition_count": 1,
        "tracked_editions": 1,
        "best_rating": 5,
        "average_rating": 5.0,
        "total_rereads": 2,
        "tracked_isbns": DUNE_ISBN13,
    }

    conn = FakePostgresConnection(
        responses=[
            FakePostgresCursor(fetchone_result=book_row),  # get_book_by_isbn
            FakePostgresCursor(fetchall_result=[book_row]),  # search_by_title
            FakePostgresCursor(fetchone_result=work_row),  # get_work_by_id
            FakePostgresCursor(fetchone_result=work_row),  # get_work_for_isbn
            FakePostgresCursor(fetchall_result=[work_row]),  # list_works
            FakePostgresCursor(fetchone_result={"total": 1}),  # query_works count
            FakePostgresCursor(fetchall_result=[work_row]),  # query_works select
            FakePostgresCursor(fetchall_result=[book_row]),  # get_work_editions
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
    dsn = os.environ["TEST_POSTGRES_URL"]
    with create_repository(dsn) as repo:
        assert isinstance(repo, PostgresBookRepository)
        book_id = repo.save_book(
            Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                genres=["Science Fiction"],
                publish_date="1965-08-01",
                language="en",
            )
        )
        repo.save_user_book("pg-smoke-user", book_id, status="completed", rating=5, rereads=1)
        items, total = repo.query_user_books(
            "pg-smoke-user",
            genre="sci-fi",
            min_rating=4,
            sort_by="rating",
            sort_dir="desc",
            limit=10,
            offset=0,
        )
        assert total >= 1
        assert any(item.book.isbn == DUNE_ISBN13 for item in items)
        assert repo.delete_user_book("pg-smoke-user", DUNE_ISBN13) is True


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

    # Punctuation-only literary_form returns 0 without querying DB
    executed_before = len(conn.executed)
    assert repo.query_user_books("local", literary_form=",,,") == ([], 0)
    assert len(conn.executed) == executed_before
