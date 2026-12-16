import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from src.core.interfaces import BookProvider
from src.core.models import Book, UserBook, Work, WorkRanking
from src.infrastructure.database import CachedBookProvider, SQLiteBookRepository

VALID_ISBN = "9780044403371"
SECOND_ISBN = "9780441172719"
THIRD_ISBN = "9780451524935"
FOURTH_ISBN = "9788499890944"
FIFTH_ISBN = "9780804429573"


@pytest.fixture
def repository() -> Iterator[SQLiteBookRepository]:
    store = SQLiteBookRepository(":memory:")
    try:
        yield store
    finally:
        store.close()


def test_book_round_trip_preserves_catalog_fields(repository: SQLiteBookRepository) -> None:
    book = Book(
        isbn=VALID_ISBN,
        title="The Hobbit",
        authors=["J. R. R. Tolkien"],
        genres=["Fantasy"],
        publish_date="1937",
        cover_url="https://example.test/cover.jpg",
    )

    repository.save_book(book)

    assert repository.get_book_by_isbn(VALID_ISBN) == book


def test_invalid_isbn_is_not_queried_or_saved(repository: SQLiteBookRepository) -> None:
    assert repository.get_book_by_isbn("9780000000000") is None
    with pytest.raises(ValueError, match="invalid ISBN"):
        repository.save_book(Book(isbn="9780000000000", title="Invalid"))


def test_save_book_is_idempotent_for_duplicate_isbn(repository: SQLiteBookRepository) -> None:
    first = Book(isbn=VALID_ISBN, title="Original title")
    duplicate = Book(isbn=VALID_ISBN, title="Replacement title")

    first_id = repository.save_book(first)
    duplicate_id = repository.save_book(duplicate)

    assert duplicate_id == first_id
    assert repository.get_book_by_isbn(VALID_ISBN) == first


def test_title_search_uses_fts5_and_treats_query_as_literal(
    repository: SQLiteBookRepository,
) -> None:
    book = Book(isbn=VALID_ISBN, title="The Hobbit")
    repository.save_book(book)

    assert repository.search_by_title("Hobbit") == [book]
    assert repository.search_by_title('" OR *') == []


def test_user_books_require_an_existing_catalog_book(repository: SQLiteBookRepository) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        repository.add_user_book(user_id="local", book_id=12345)

    book_id = repository.save_book(Book(isbn=VALID_ISBN, title="The Hobbit"))
    user_book_id = repository.add_user_book(
        user_id="local",
        book_id=book_id,
        rereads=0,
    )

    assert user_book_id > 0


class StubProvider(BookProvider):
    def __init__(self, book: Book | None) -> None:
        self.book = book
        self.requested_isbns: list[str] = []

    def get_by_isbn(self, isbn: str) -> Book | None:
        self.requested_isbns.append(isbn)
        return self.book


def test_book_round_trip_preserves_none_genres(repository: SQLiteBookRepository) -> None:
    book = Book(isbn=VALID_ISBN, title="The Hobbit", genres=None)

    repository.save_book(book)

    assert repository.get_book_by_isbn(VALID_ISBN) == book


def test_title_search_returns_empty_for_blank_query(repository: SQLiteBookRepository) -> None:
    repository.save_book(Book(isbn=VALID_ISBN, title="The Hobbit"))

    assert repository.search_by_title("   ") == []


def test_add_user_book_enforces_domain_validation_and_uniqueness(
    repository: SQLiteBookRepository,
) -> None:
    book_id = repository.save_book(Book(isbn=VALID_ISBN, title="The Hobbit"))

    with pytest.raises(ValueError, match="user_id must not be empty"):
        repository.add_user_book(user_id="   ", book_id=book_id)

    with pytest.raises(ValueError, match="Invalid reading status"):
        repository.add_user_book(user_id="local", book_id=book_id, status="finished")

    with pytest.raises(ValueError, match="Rating must be an integer"):
        repository.add_user_book(user_id="local", book_id=book_id, rating=11)

    with pytest.raises(ValueError, match="Rating must be an integer"):
        repository.add_user_book(user_id="local", book_id=book_id, rating=-1)

    with pytest.raises(ValueError, match="Rereads must be a non-negative integer"):
        repository.add_user_book(user_id="local", book_id=book_id, rereads=-1)

    with pytest.raises(ValueError, match="Invalid read date"):
        repository.add_user_book(user_id="local", book_id=book_id, read_date="2024-02-30")

    repository.add_user_book(user_id="local", book_id=book_id)
    with pytest.raises(sqlite3.IntegrityError):
        repository.add_user_book(user_id="local", book_id=book_id)


def test_save_user_book_upserts_existing_record_and_normalizes_fields(
    repository: SQLiteBookRepository,
) -> None:
    book = Book(isbn="044-117 271-7", title="Dune", authors=["Frank Herbert"])
    book_id = repository.save_book(book)

    first_id = repository.save_user_book(
        user_id=" local ",
        book_id=book_id,
        status=" Reading ",
        rating=None,
        rereads=0,
        notes="   ",
        read_date="",
    )
    second_id = repository.save_user_book(
        user_id="local",
        book_id=book_id,
        status="Completed",
        rating=5,
        rereads=2,
        notes="  Desert classic  ",
        read_date="August 1, 2025",
    )

    assert second_id == first_id
    record = repository.get_user_book_by_isbn("local", "0441172717")
    assert record == UserBook(
        id=first_id,
        user_id="local",
        book=Book(isbn=SECOND_ISBN, title="Dune", authors=["Frank Herbert"]),
        status="completed",
        rating=5,
        rereads=2,
        notes="Desert classic",
        read_date="2025-08-01",
    )
    assert repository.get_user_book_by_isbn("local", SECOND_ISBN) == record


def test_get_user_book_by_isbn_handles_invalid_and_missing_records(
    repository: SQLiteBookRepository,
) -> None:
    assert repository.get_user_book_by_isbn("local", "not-an-isbn") is None
    assert repository.get_user_book_by_isbn("local", VALID_ISBN) is None

    with pytest.raises(ValueError, match="user_id must not be empty"):
        repository.get_user_book_by_isbn("  ", VALID_ISBN)


def test_list_user_books_orders_by_title_and_isolates_users(
    repository: SQLiteBookRepository,
) -> None:
    hobbit = Book(isbn=VALID_ISBN, title="The Hobbit", authors=["J. R. R. Tolkien"])
    dune = Book(isbn=SECOND_ISBN, title="Dune", authors=["Frank Herbert"])
    hobbit_id = repository.save_book(hobbit)
    dune_id = repository.save_book(dune)

    hobbit_record_id = repository.save_user_book(
        user_id="local",
        book_id=hobbit_id,
        status="completed",
        rating=5,
    )
    dune_record_id = repository.save_user_book(
        user_id="local",
        book_id=dune_id,
        status="to_read",
    )
    repository.save_user_book(
        user_id="other-user",
        book_id=hobbit_id,
        status="abandoned",
        rating=2,
    )

    local_books = repository.list_user_books("local")
    assert local_books == [
        UserBook(id=dune_record_id, user_id="local", book=dune, status="to_read"),
        UserBook(id=hobbit_record_id, user_id="local", book=hobbit, status="completed", rating=5),
    ]
    assert repository.get_user_book_by_isbn("other-user", VALID_ISBN) is not None
    assert repository.get_user_book_by_isbn("other-user", SECOND_ISBN) is None

    with pytest.raises(ValueError, match="user_id must not be empty"):
        repository.list_user_books("")


def test_repository_upgrades_legacy_milestone3_schema_with_unique_upsert(tmp_path) -> None:
    db_path = tmp_path / "legacy.db"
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
                status TEXT,
                rating INTEGER,
                rereads INTEGER NOT NULL DEFAULT 0 CHECK (rereads >= 0),
                notes TEXT,
                read_date TEXT
            );
            """
        )
    conn.close()

    with SQLiteBookRepository(db_path) as repo:
        book_id = repo.save_book(Book(isbn=VALID_ISBN, title="The Hobbit"))
        first_id = repo.save_user_book("local", book_id, status="to_read")
        second_id = repo.save_user_book("local", book_id, status="completed", rating=4)
        record = repo.get_user_book_by_isbn("local", VALID_ISBN)

    assert second_id == first_id
    assert record is not None
    assert record.status == "completed"
    assert record.rating == 4


def test_cached_provider_uses_database_after_first_fetch(
    repository: SQLiteBookRepository,
) -> None:
    book = Book(isbn=VALID_ISBN, title="The Hobbit")
    source = StubProvider(book)
    provider = CachedBookProvider(source, repository)

    assert provider.get_by_isbn(VALID_ISBN) == book
    assert provider.get_by_isbn("978-0-04-440337-1") == book
    assert source.requested_isbns == [VALID_ISBN]


def test_cached_provider_rejects_invalid_isbn_without_source_call(
    repository: SQLiteBookRepository,
) -> None:
    source = StubProvider(Book(isbn=VALID_ISBN, title="The Hobbit"))
    provider = CachedBookProvider(source, repository)

    assert provider.get_by_isbn("9780000000000") is None
    assert source.requested_isbns == []


def test_cached_provider_returns_none_when_source_misses(
    repository: SQLiteBookRepository,
) -> None:
    source = StubProvider(None)
    provider = CachedBookProvider(source, repository)

    assert provider.get_by_isbn(VALID_ISBN) is None
    assert repository.get_book_by_isbn(VALID_ISBN) is None


def test_cached_provider_raises_on_mismatched_isbn_from_source(
    repository: SQLiteBookRepository,
) -> None:
    mismatched_book = Book(isbn="0441172717", title="Dune")
    source = StubProvider(mismatched_book)
    provider = CachedBookProvider(source, repository)

    with pytest.raises(ValueError, match="mismatched ISBN"):
        provider.get_by_isbn(VALID_ISBN)
    assert repository.get_book_by_isbn(VALID_ISBN) is None


def test_repository_canonicalizes_isbn10_and_isbn13_to_same_row(
    repository: SQLiteBookRepository,
) -> None:
    isbn10_book = Book(isbn="044-117 271-7", title="Dune")
    isbn13_book = Book(isbn="9780441172719", title="Dune (duplicate)")

    first_id = repository.save_book(isbn10_book)
    second_id = repository.save_book(isbn13_book)

    assert second_id == first_id
    stored = repository.get_book_by_isbn("0441172717")
    assert stored == Book(isbn="9780441172719", title="Dune")
    assert repository.get_book_by_isbn("9780441172719") == stored


def test_cached_provider_matches_isbn10_query_with_isbn13_provider_response(
    repository: SQLiteBookRepository,
) -> None:
    provider_book = Book(isbn="9780441172719", title="Dune")
    source = StubProvider(provider_book)
    provider = CachedBookProvider(source, repository)

    first_result = provider.get_by_isbn("044-117 271-7")
    second_result = provider.get_by_isbn("978-0-441-17271-9")

    assert first_result == provider_book
    assert second_result == provider_book
    assert source.requested_isbns == ["0441172717"]


def test_book_round_trip_preserves_edition_and_work_fields(
    repository: SQLiteBookRepository,
) -> None:
    book = Book(
        isbn=THIRD_ISBN,
        title="1984",
        authors=["George Orwell"],
        genres=["Classics", "Science Fiction"],
        publish_date="1949-06-08",
        work_id="openlibrary:/works/OL1168083W",
        cover_url="https://example.test/1984.jpg",
        language="en",
        publisher="Signet Classics",
    )

    repository.save_book(book)

    assert repository.get_book_by_isbn(THIRD_ISBN) == book
    work = repository.get_work_for_isbn(THIRD_ISBN)
    assert work == Work(
        id=1,
        canonical_title="1984",
        authors=["George Orwell"],
        genres=["Classics", "Science Fiction"],
        first_publish_date="1949-06-08",
        external_key="openlibrary:/works/OL1168083W",
        match_key="1984|george orwell",
    )


def test_dual_key_work_resolution_converges_and_backfills_across_providers(
    repository: SQLiteBookRepository,
) -> None:
    # 1. Google Books saves Dune (English, no Open Library work key)
    repository.save_book(
        Book(
            isbn=SECOND_ISBN,
            title="Dune (Deluxe Edition)",
            authors=["Frank Herbert"],
            genres=["Science Fiction"],
            publish_date="1990",
            language="en",
            publisher="Ace Books",
        )
    )
    # 2. Open Library saves another English edition (matches via match_key, backfills external_key)
    repository.save_book(
        Book(
            isbn=FIFTH_ISBN,
            title="Dune",
            authors=["Frank Herbert"],
            genres=["Classics", "Science Fiction"],
            publish_date="1965-08-01",
            work_id="/works/OL893415W",
            language="en",
            publisher="Chilton Books",
        )
    )
    # 3. Open Library saves Spanish edition (matches directly via backfilled external_key)
    repository.save_book(
        Book(
            isbn=FOURTH_ISBN,
            title="Duna",
            authors=["Frank Herbert"],
            genres=["Science Fiction"],
            publish_date="2020",
            work_id="openlibrary:/works/OL893415W",
            language="es",
            publisher="Debolsillo",
        )
    )

    works = repository.list_works()
    assert len(works) == 1
    work = works[0]
    assert work.external_key == "openlibrary:/works/OL893415W"
    assert work.genres == ["Classics", "Science Fiction"]
    assert work.first_publish_date == "1965-08-01"

    editions = repository.get_work_editions(work.id)
    assert [edition.isbn for edition in editions] == [SECOND_ISBN, FIFTH_ISBN, FOURTH_ISBN]
    assert [edition.language for edition in editions] == ["en", "en", "es"]
    assert all(edition.work_id == "openlibrary:/works/OL893415W" for edition in editions)


def test_incomplete_or_distinct_books_do_not_falsely_merge(
    repository: SQLiteBookRepository,
) -> None:
    repository.save_book(Book(isbn=VALID_ISBN, title="Unknown title", authors=[]))
    repository.save_book(Book(isbn=SECOND_ISBN, title="Unknown title", authors=[]))
    repository.save_book(Book(isbn=THIRD_ISBN, title="1984", authors=["George Orwell"]))
    repository.save_book(Book(isbn=FOURTH_ISBN, title="Animal Farm", authors=["George Orwell"]))

    assert len(repository.list_works()) == 4


def test_link_edition_to_work_relinks_and_cleans_up_orphaned_work(
    repository: SQLiteBookRepository,
) -> None:
    repository.save_book(
        Book(
            isbn=THIRD_ISBN,
            title="The Name of the Wind",
            authors=["Patrick Rothfuss"],
            genres=["Fantasy"],
            publish_date="2007",
            language="en",
        )
    )
    repository.save_book(
        Book(
            isbn=FOURTH_ISBN,
            title="El nombre del viento",
            authors=["Patrick Rothfuss"],
            genres=["Classics", "Fantasy"],
            publish_date="2009",
            work_id="openlibrary:/works/OL8479867W",
            language="es",
        )
    )
    en_work = repository.get_work_for_isbn(THIRD_ISBN)
    es_work = repository.get_work_for_isbn(FOURTH_ISBN)
    assert en_work is not None and es_work is not None and en_work.id != es_work.id

    repository.link_edition_to_work(FOURTH_ISBN, en_work.id)

    assert repository.get_work_by_id(es_work.id) is None
    updated_work = repository.get_work_by_id(en_work.id)
    assert updated_work is not None
    assert updated_work.external_key == "openlibrary:/works/OL8479867W"
    assert updated_work.genres == ["Classics", "Fantasy"]
    assert len(repository.get_work_editions(en_work.id)) == 2

    with pytest.raises(ValueError, match="invalid ISBN"):
        repository.link_edition_to_work("bad-isbn", en_work.id)
    with pytest.raises(ValueError, match="not found"):
        repository.link_edition_to_work(FIFTH_ISBN, en_work.id)
    with pytest.raises(ValueError, match="not found"):
        repository.link_edition_to_work(THIRD_ISBN, 99999)


def test_link_edition_to_work_keeps_old_work_when_other_editions_remain(
    repository: SQLiteBookRepository,
) -> None:
    repository.save_book(
        Book(
            isbn=THIRD_ISBN,
            title="The Hobbit",
            authors=["J. R. R. Tolkien"],
            work_id="openlibrary:/works/OL262758W",
            language="en",
        )
    )
    repository.save_book(
        Book(
            isbn=FOURTH_ISBN,
            title="El Hobbit",
            authors=["J. R. R. Tolkien"],
            work_id="openlibrary:/works/OL262758W",
            language="es",
        )
    )
    repository.save_book(
        Book(
            isbn=FIFTH_ISBN,
            title="The Silmarillion",
            authors=["J. R. R. Tolkien"],
            language="en",
        )
    )
    hobbit_work = repository.get_work_for_isbn(THIRD_ISBN)
    silm_work = repository.get_work_for_isbn(FIFTH_ISBN)
    assert hobbit_work is not None and silm_work is not None

    repository.link_edition_to_work(FOURTH_ISBN, silm_work.id)

    kept_old_work = repository.get_work_by_id(hobbit_work.id)
    updated_target = repository.get_work_by_id(silm_work.id)
    assert kept_old_work is not None
    assert kept_old_work.external_key == "openlibrary:/works/OL262758W"
    assert [edition.isbn for edition in repository.get_work_editions(hobbit_work.id)] == [
        THIRD_ISBN
    ]
    assert updated_target is not None
    assert updated_target.external_key is None
    assert len(repository.get_work_editions(silm_work.id)) == 2


def test_merge_works_combines_editions_metadata_and_handles_self_merge(
    repository: SQLiteBookRepository,
) -> None:
    repository.save_book(
        Book(
            isbn=THIRD_ISBN,
            title="The Fellowship of the Ring",
            authors=["J. R. R. Tolkien"],
            genres=["Fantasy"],
            publish_date="1954",
            language="en",
        )
    )
    repository.save_book(
        Book(
            isbn=FOURTH_ISBN,
            title="La Comunidad del Anillo",
            authors=["J. R. R. Tolkien"],
            genres=["Classics"],
            publish_date="1978",
            work_id="openlibrary:/works/OL27448W",
            language="es",
        )
    )
    target = repository.get_work_for_isbn(THIRD_ISBN)
    source = repository.get_work_for_isbn(FOURTH_ISBN)
    assert target is not None and source is not None

    merged = repository.merge_works(source.id, target.id)
    assert merged.id == target.id
    assert merged.external_key == "openlibrary:/works/OL27448W"
    assert merged.genres == ["Classics", "Fantasy"]
    assert merged.first_publish_date == "1954"
    assert repository.get_work_by_id(source.id) is None
    assert len(repository.get_work_editions(target.id)) == 2
    assert repository.merge_works(target.id, target.id) == merged

    with pytest.raises(ValueError, match="not found"):
        repository.merge_works(99999, target.id)


def test_merge_works_preserves_target_external_key_when_both_works_have_keys(
    repository: SQLiteBookRepository,
) -> None:
    repository.save_book(
        Book(
            isbn=THIRD_ISBN,
            title="1984",
            authors=["George Orwell"],
            work_id="openlibrary:/works/OL1168083W",
            language="en",
        )
    )
    repository.save_book(
        Book(
            isbn=FOURTH_ISBN,
            title="Nineteen Eighty-Four",
            authors=["George Orwell"],
            work_id="openlibrary:/works/OL9999999W",
            language="en",
        )
    )
    target = repository.get_work_for_isbn(THIRD_ISBN)
    source = repository.get_work_for_isbn(FOURTH_ISBN)
    assert target is not None and source is not None

    merged = repository.merge_works(source.id, target.id)
    assert merged.external_key == "openlibrary:/works/OL1168083W"
    assert repository.get_work_by_id(source.id) is None
    assert len(repository.get_work_editions(target.id)) == 2


def test_list_user_work_rankings_aggregates_across_editions(
    repository: SQLiteBookRepository,
) -> None:
    en_1984_id = repository.save_book(
        Book(
            isbn=THIRD_ISBN,
            title="1984",
            authors=["George Orwell"],
            genres=["Science Fiction"],
            publish_date="1949",
            work_id="openlibrary:/works/OL1168083W",
            language="en",
        )
    )
    es_1984_id = repository.save_book(
        Book(
            isbn=FOURTH_ISBN,
            title="1984",
            authors=["George Orwell"],
            genres=["Classics"],
            publish_date="2013",
            work_id="openlibrary:/works/OL1168083W",
            language="es",
        )
    )
    # Extra untracked edition of 1984 in catalog
    repository.save_book(
        Book(
            isbn=FIFTH_ISBN,
            title="1984",
            authors=["George Orwell"],
            work_id="openlibrary:/works/OL1168083W",
            language="fr",
        )
    )
    hobbit_id = repository.save_book(
        Book(
            isbn=VALID_ISBN,
            title="The Hobbit",
            authors=["J. R. R. Tolkien"],
            genres=["Fantasy"],
            publish_date="1937",
            language="en",
        )
    )

    repository.save_user_book("local", en_1984_id, status="completed", rating=5, rereads=1)
    repository.save_user_book("local", es_1984_id, status="completed", rating=4, rereads=2)
    repository.save_user_book("local", hobbit_id, status="to_read", rating=None, rereads=0)
    repository.save_user_book("other", hobbit_id, status="completed", rating=5, rereads=4)

    rankings = repository.list_user_work_rankings("local")
    assert len(rankings) == 2
    first, second = rankings
    assert isinstance(first, WorkRanking)
    assert first.work.canonical_title == "1984"
    assert first.edition_count == 3
    assert first.tracked_editions == 2
    assert first.best_rating == 5
    assert first.average_rating == 4.5
    assert first.total_rereads == 3
    assert first.isbns == sorted([THIRD_ISBN, FOURTH_ISBN])

    assert second.work.canonical_title == "The Hobbit"
    assert second.best_rating is None
    assert second.average_rating is None
    assert second.tracked_editions == 1
    assert second.total_rereads == 0


def test_repository_migrates_legacy_catalog_rows_and_backfills_works(tmp_path) -> None:
    db_path = tmp_path / "legacy_m4.db"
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
            INSERT INTO books_catalog (isbn, title, authors, genres, publish_date)
            VALUES (
                '9780451524935',
                '  1984  ',
                '["Orwell, George"]',
                '["Protected DAISY", "Fiction", "Sci-Fi", "Classics"]',
                'June 8, 1949'
            );
            INSERT INTO user_books (user_id, book_id, status, rating, rereads)
            VALUES ('local', 1, 'completed', 5, 1);
            """
        )
    conn.close()

    with SQLiteBookRepository(db_path) as repo:
        work = repo.get_work_for_isbn(THIRD_ISBN)
        rankings = repo.list_user_work_rankings("local")
        fts_matches = repo.search_by_title("1984")
        assert work is not None
        assert work.canonical_title == "1984"
        assert work.authors == ["George Orwell"]
        assert work.genres == ["Classics", "Science Fiction"]
        assert work.first_publish_date == "1949-06-08"
        assert work.match_key == "1984|george orwell"
        assert len(rankings) == 1
        assert rankings[0].best_rating == 5
        assert [book.isbn for book in fts_matches] == [THIRD_ISBN]


def test_update_and_delete_user_book_affect_only_target_user_record(
    repository: SQLiteBookRepository,
) -> None:
    book_id = repository.save_book(
        Book(isbn=SECOND_ISBN, title="Dune", authors=["Frank Herbert"], language="en")
    )
    repository.save_user_book("local", book_id, status="to_read")
    repository.save_user_book("other", book_id, status="completed", rating=5)

    updated = repository.update_user_book(
        "local",
        "044-117 271-7",
        status="completed",
        rating=4,
        rereads=1,
        notes="  Great sci-fi  ",
        read_date="August 1, 2025",
    )
    assert updated is not None
    assert updated.status == "completed"
    assert updated.rating == 4
    assert updated.rereads == 1
    assert updated.notes == "Great sci-fi"
    assert updated.read_date == "2025-08-01"

    assert repository.update_user_book("local", THIRD_ISBN, status="reading") is None
    assert repository.update_user_book("local", "not-an-isbn", status="reading") is None

    assert repository.delete_user_book("local", "0441172717") is True
    assert repository.delete_user_book("local", SECOND_ISBN) is False
    assert repository.delete_user_book("local", "not-an-isbn") is False

    # Shared catalog, work, and other user's tracking record must remain intact.
    assert repository.get_user_book_by_isbn("local", SECOND_ISBN) is None
    assert repository.get_user_book_by_isbn("other", SECOND_ISBN) is not None
    assert repository.get_book_by_isbn(SECOND_ISBN) is not None
    assert repository.get_work_for_isbn(SECOND_ISBN) is not None


def test_query_user_books_filters_sorts_and_paginates_deterministically(
    repository: SQLiteBookRepository,
) -> None:
    dune_id = repository.save_book(
        Book(
            isbn=SECOND_ISBN,
            title="Dune",
            authors=["Frank Herbert"],
            genres=["Science Fiction"],
            publish_date="1965-08-01",
            language="en",
        )
    )
    en_1984_id = repository.save_book(
        Book(
            isbn=THIRD_ISBN,
            title="1984",
            authors=["George Orwell"],
            genres=["Classics", "Science Fiction"],
            publish_date="1949-06-08",
            language="en",
        )
    )
    es_1984_id = repository.save_book(
        Book(
            isbn=FOURTH_ISBN,
            title="1984 (100% Edicion)",
            authors=["George Orwell"],
            genres=["Fiction"],
            publish_date="2013",
            language="es",
        )
    )
    hobbit_id = repository.save_book(
        Book(
            isbn=VALID_ISBN,
            title="The Hobbit",
            authors=["J. R. R. Tolkien"],
            genres=["Fantasy"],
            publish_date="1937",
            language="en",
        )
    )
    untitled_id = repository.save_book(
        Book(
            isbn=FIFTH_ISBN,
            title="Notes Without Genre",
            authors=[],
            genres=None,
            publish_date=None,
            language=None,
        )
    )

    repository.save_user_book(
        "local", dune_id, status="completed", rating=5, rereads=3, read_date="2025-01-10"
    )
    repository.save_user_book(
        "local", en_1984_id, status="completed", rating=4, rereads=1, read_date="2025-06-15"
    )
    repository.save_user_book(
        "local", es_1984_id, status="reading", rating=3, rereads=0, read_date=None
    )
    repository.save_user_book(
        "local", hobbit_id, status="to_read", rating=None, rereads=2, read_date=None
    )
    repository.save_user_book(
        "local", untitled_id, status="abandoned", rating=None, rereads=0, read_date="2024-03-01"
    )
    repository.save_user_book("other", dune_id, status="completed", rating=5)

    # Genre exactness: 'fiction' must NOT match 'Science Fiction'; 'sci-fi' normalizes cleanly.
    fiction_items, fiction_total = repository.query_user_books("local", genre="fiction")
    assert fiction_total == 1
    assert [item.book.isbn for item in fiction_items] == [FOURTH_ISBN]

    scifi_items, scifi_total = repository.query_user_books("local", genre="sci-fi")
    assert scifi_total == 2
    assert [item.book.isbn for item in scifi_items] == [THIRD_ISBN, SECOND_ISBN]

    # Escaped LIKE wildcards: '%' must match literal '%', not every title.
    pct_items, pct_total = repository.query_user_books("local", title="100%")
    assert pct_total == 1
    assert [item.book.isbn for item in pct_items] == [FOURTH_ISBN]

    # Combined filters: q + status + min_rating + language
    combined_items, combined_total = repository.query_user_books(
        "local",
        q="orwell",
        status="completed",
        min_rating=4,
        language="en-US",
    )
    assert combined_total == 1
    assert [item.book.isbn for item in combined_items] == [THIRD_ISBN]

    # Sorting with NULLs always last across both asc & desc
    by_rating_desc, _ = repository.query_user_books("local", sort_by="rating", sort_dir="desc")
    assert [item.rating for item in by_rating_desc] == [5, 4, 3, None, None]

    by_rating_asc, _ = repository.query_user_books("local", sort_by="rating", sort_dir="asc")
    assert [item.rating for item in by_rating_asc] == [3, 4, 5, None, None]

    by_author_asc, _ = repository.query_user_books("local", sort_by="author", sort_dir="asc")
    assert by_author_asc[-1].book.isbn == FIFTH_ISBN

    by_read_date_desc, _ = repository.query_user_books(
        "local", sort_by="read_date", sort_dir="desc"
    )
    assert [item.read_date for item in by_read_date_desc] == [
        "2025-06-15",
        "2025-01-10",
        "2024-03-01",
        None,
        None,
    ]

    by_rereads_desc, _ = repository.query_user_books("local", sort_by="rereads", sort_dir="desc")
    assert [item.rereads for item in by_rereads_desc] == [3, 2, 1, 0, 0]

    by_publish_asc, _ = repository.query_user_books("local", sort_by="publish_date", sort_dir="asc")
    assert [item.book.publish_date for item in by_publish_asc] == [
        "1937",
        "1949-06-08",
        "1965-08-01",
        "2013",
        None,
    ]

    by_status_asc, _ = repository.query_user_books("local", sort_by="status", sort_dir="asc")
    assert [item.status for item in by_status_asc] == [
        "abandoned",
        "completed",
        "completed",
        "reading",
        "to_read",
    ]

    by_created_desc, _ = repository.query_user_books("local", sort_by="created_at", sort_dir="desc")
    assert by_created_desc[0].book.isbn == FIFTH_ISBN
    assert by_created_desc[-1].book.isbn == SECOND_ISBN

    # Pagination preserves exact total across slices
    page1, total1 = repository.query_user_books("local", limit=2, offset=0)
    page2, total2 = repository.query_user_books("local", limit=2, offset=2)
    page3, total3 = repository.query_user_books("local", limit=2, offset=4)
    assert total1 == total2 == total3 == 5
    assert len(page1) == 2 and len(page2) == 2 and len(page3) == 1
    assert len({item.book.isbn for item in [*page1, *page2, *page3]}) == 5

    # Works & rankings pagination
    works_page, works_total = repository.query_works(q="orwell", limit=1, offset=0)
    assert works_total == 1
    assert len(works_page) == 1

    rankings_page, rankings_total = repository.query_user_work_rankings("local", limit=2, offset=0)
    assert rankings_total == 4
    assert len(rankings_page) == 2

    # Validation errors on bad sort or pagination args
    with pytest.raises(ValueError, match="Invalid sort options"):
        repository.query_user_books("local", sort_by="isbn; DROP TABLE works;")
    with pytest.raises(ValueError, match="limit"):
        repository.query_user_books("local", limit=101)
    with pytest.raises(ValueError, match="offset"):
        repository.query_user_books("local", offset=-1)
    with pytest.raises(ValueError, match="limit"):
        repository.query_user_books("local", limit=True)
    with pytest.raises(ValueError, match="offset"):
        repository.query_user_books("local", offset=False)
    with pytest.raises(ValueError, match="Rating"):
        repository.query_user_books("local", min_rating=True)


def test_sqlite_work_enrichment_unions_authors_across_editions(
    repository: SQLiteBookRepository,
) -> None:
    repository.save_book(
        Book(
            isbn=THIRD_ISBN,
            title="Good Omens",
            authors=["Neil Gaiman"],
            work_id="/works/OL999W",
        )
    )
    repository.save_book(
        Book(
            isbn=FOURTH_ISBN,
            title="Buenos presagios",
            authors=["Terry Pratchett", "Neil Gaiman"],
            work_id="/works/OL999W",
        )
    )
    work = repository.get_work_for_isbn(THIRD_ISBN)
    assert work is not None
    assert work.authors == ["Neil Gaiman", "Terry Pratchett"]


def test_sqlite_patch_user_book_and_edge_cases(repository: SQLiteBookRepository) -> None:
    book_id = repository.save_book(Book(isbn=SECOND_ISBN, title="Dune", authors=["Frank Herbert"]))
    repository.save_user_book(
        "local",
        book_id,
        status="completed",
        rating=5,
        rereads=2,
        notes="Original note",
        read_date="2025-08-01",
    )

    # Partial update preserves omitted fields
    patched = repository.patch_user_book("local", "0441172717", rating=4)
    assert patched is not None
    assert patched.status == "completed"
    assert patched.rating == 4
    assert patched.rereads == 2
    assert patched.notes == "Original note"
    assert patched.read_date == "2025-08-01"

    # Explicit None clears nullable fields
    cleared = repository.patch_user_book("local", SECOND_ISBN, notes=None, read_date=None)
    assert cleared is not None
    assert cleared.notes is None
    assert cleared.read_date is None
    assert cleared.rating == 4

    # Empty patch returns unchanged record
    noop = repository.patch_user_book("local", SECOND_ISBN)
    assert noop == cleared
    assert repository.patch_user_book("local", "not-an-isbn", rating=3) is None
    assert repository.patch_user_book("local", THIRD_ISBN, rating=3) is None


def test_sqlite_schema_constraints_cascade_fts_triggers_and_underscore_escaping(
    repository: SQLiteBookRepository,
) -> None:
    book_id = repository.save_book(
        Book(isbn=SECOND_ISBN, title="Dune_Special", authors=["Frank Herbert"])
    )
    repository.save_book(Book(isbn=THIRD_ISBN, title="DuneXSpecial", authors=["Frank Herbert"]))
    repository.save_user_book("local", book_id, status="reading")

    # '_' in LIKE pattern must match literal underscore, not single-char wildcard
    matches, total = repository.query_user_books("local", title="Dune_")
    assert total == 1
    assert matches[0].book.isbn == SECOND_ISBN

    # Raw SQL CHECK constraints reject out-of-range rating and negative rereads
    with pytest.raises(sqlite3.IntegrityError):
        repository._connection.execute(
            "UPDATE user_books SET rating = 11 WHERE user_id = 'local' AND book_id = ?",
            (book_id,),
        )
    with pytest.raises(sqlite3.IntegrityError):
        repository._connection.execute(
            "UPDATE user_books SET rating = -1 WHERE user_id = 'local' AND book_id = ?",
            (book_id,),
        )
    with pytest.raises(sqlite3.IntegrityError):
        repository._connection.execute(
            "UPDATE user_books SET rereads = -1 WHERE user_id = 'local' AND book_id = ?",
            (book_id,),
        )

    # FTS5 update trigger reflects title updates; ON DELETE RESTRICT protects tracked books
    with repository._connection:
        repository._connection.execute(
            "UPDATE books_catalog SET title = 'Arrakis Chronicles' WHERE id = ?",
            (book_id,),
        )
    assert [b.isbn for b in repository.search_by_title("Arrakis")] == [SECOND_ISBN]
    assert repository.search_by_title("Dune_Special") == []

    with pytest.raises(sqlite3.IntegrityError):
        repository._connection.execute("DELETE FROM books_catalog WHERE id = ?", (book_id,))

    # Deleting the user cascades user_books (GDPR), allowing catalog deletion & FTS5 delete trigger
    with repository._connection:
        repository._connection.execute("DELETE FROM users WHERE id = 'local'")
    assert repository.get_user_book_by_isbn("local", SECOND_ISBN) is None

    with repository._connection:
        repository._connection.execute("DELETE FROM books_catalog WHERE id = ?", (book_id,))
    assert repository.search_by_title("Arrakis") == []


def test_link_edition_noop_and_merge_missing_target_error(
    repository: SQLiteBookRepository,
) -> None:
    repository.save_book(Book(isbn=SECOND_ISBN, title="Dune", authors=["Frank Herbert"]))
    work = repository.get_work_for_isbn(SECOND_ISBN)
    assert work is not None

    # Linking edition to its own current work is a safe no-op
    repository.link_edition_to_work(SECOND_ISBN, work.id)
    assert repository.get_work_for_isbn(SECOND_ISBN) == work

    with pytest.raises(ValueError, match="not found"):
        repository.merge_works(work.id, 999_999)


def test_query_user_books_unrecognized_genre_returns_zero_matches(
    repository: SQLiteBookRepository,
) -> None:
    other_id = repository.save_book(
        Book(
            isbn=SECOND_ISBN,
            title="Collected Poems",
            authors=["Some Poet"],
            genres=["Other"],
        )
    )
    scifi_id = repository.save_book(
        Book(
            isbn=THIRD_ISBN,
            title="Dune",
            authors=["Frank Herbert"],
            genres=["Science Fiction"],
        )
    )
    repository.save_user_book("local", other_id, status="completed", rating=4)
    repository.save_user_book("local", scifi_id, status="completed", rating=5)

    # Unrecognized genre must NOT silently map to "Other"
    poetry_items, poetry_total = repository.query_user_books("local", genre="Poetry")
    assert poetry_items == []
    assert poetry_total == 0

    noisy_items, noisy_total = repository.query_user_books("local", genre="Protected DAISY")
    assert noisy_items == []
    assert noisy_total == 0

    # Explicit "Other" query matches books tagged "Other"
    other_items, other_total = repository.query_user_books("local", genre="other")
    assert other_total == 1
    assert [item.book.isbn for item in other_items] == [SECOND_ISBN]

    # Invalid companion filters still raise ValueError even when genre is unrecognized
    with pytest.raises(ValueError, match="Invalid reading status"):
        repository.query_user_books("local", genre="Poetry", status="bogus")
    with pytest.raises(ValueError, match="Rating"):
        repository.query_user_books("local", genre="Poetry", min_rating=11)


def test_literary_form_and_format_persistence_filtering_and_constraint(
    repository: SQLiteBookRepository,
    tmp_path: Path,
) -> None:
    novel_id = repository.save_book(
        Book(
            isbn=SECOND_ISBN,
            title="Dune",
            authors=["Frank Herbert"],
            literary_form="  Novel  ",  # type: ignore[arg-type]
            format="paperback",
            page_count=412,
        )
    )
    audio_id = repository.save_book(
        Book(
            isbn=THIRD_ISBN,
            title="Selected Stories",
            authors=["Jorge Luis Borges"],
            literary_form="Short Stories",  # type: ignore[arg-type]
            format="Audiobook",  # type: ignore[arg-type]
            duration_minutes=480,
        )
    )
    repository.save_user_book("local", novel_id, status="completed", rating=5)
    repository.save_user_book("local", audio_id, status="reading")

    loaded = repository.get_book_by_isbn(SECOND_ISBN)
    assert loaded is not None
    assert loaded.literary_form == "novel"
    assert loaded.format == "paperback"
    assert loaded.page_count == 412

    work = repository.get_work_for_isbn(SECOND_ISBN)
    assert work is not None
    assert work.literary_form == "novel"

    loaded_audio = repository.get_book_by_isbn(THIRD_ISBN)
    assert loaded_audio is not None
    assert loaded_audio.literary_form == "short_stories"
    assert loaded_audio.format == "audiobook"
    assert loaded_audio.duration_minutes == 480

    # Search by title preserves literary_form and format
    searched = repository.search_by_title("Dune")
    assert len(searched) == 1
    assert searched[0].literary_form == "novel"
    assert searched[0].format == "paperback"

    # Filter by format and literary_form
    paperbacks, pb_total = repository.query_user_books("local", book_format="Paperback")
    assert pb_total == 1
    assert paperbacks[0].book.isbn == SECOND_ISBN

    stories, stories_total = repository.query_user_books("local", literary_form="short stories")
    assert stories_total == 1
    assert stories[0].book.isbn == THIRD_ISBN

    none_items, none_total = repository.query_user_books(
        "local", literary_form="Novel", book_format="Audiobook"
    )
    assert none_items == []
    assert none_total == 0

    with pytest.raises(ValueError, match="Invalid format"):
        repository.query_user_books("local", book_format="Scroll")

    with pytest.raises(ValueError, match="Invalid literary form"):
        repository.query_user_books("local", literary_form="fanfic")

    with pytest.raises(ValueError, match="Invalid format"):
        repository.save_book(
            Book(
                isbn=FOURTH_ISBN,
                title="Invalid Format Book",
                format="Scroll",  # type: ignore[arg-type]
            )
        )

    # DB-level CHECK constraints reject invalid format, literary_form, page_count, duration_minutes
    with pytest.raises(sqlite3.IntegrityError):
        repository._connection.execute(
            "UPDATE books_catalog SET format = 'Scroll' WHERE id = ?",
            (novel_id,),
        )
    with pytest.raises(sqlite3.IntegrityError):
        repository._connection.execute(
            "UPDATE works SET literary_form = 'fanfic' WHERE id = ?",
            (work.id,),
        )
    with pytest.raises(sqlite3.IntegrityError):
        repository._connection.execute(
            "UPDATE books_catalog SET page_count = 0 WHERE id = ?",
            (novel_id,),
        )
    with pytest.raises(sqlite3.IntegrityError):
        repository._connection.execute(
            "UPDATE books_catalog SET duration_minutes = -5 WHERE id = ?",
            (audio_id,),
        )

    # Additive migration adds new columns to legacy SQLite DBs
    legacy_db = tmp_path / "legacy_pre_format.db"
    conn = sqlite3.connect(legacy_db)
    try:
        conn.executescript(
            """
            CREATE TABLE works (
                id INTEGER PRIMARY KEY,
                external_key TEXT UNIQUE,
                match_key TEXT NOT NULL DEFAULT '',
                canonical_title TEXT NOT NULL,
                authors TEXT NOT NULL,
                genres TEXT NOT NULL DEFAULT '[]',
                first_publish_date TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE books_catalog (
                id INTEGER PRIMARY KEY,
                isbn TEXT NOT NULL UNIQUE,
                work_id INTEGER REFERENCES works(id),
                title TEXT NOT NULL,
                authors TEXT NOT NULL,
                genres TEXT,
                publish_date TEXT,
                language TEXT,
                publisher TEXT,
                cover_url TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO books_catalog (isbn, title, authors)
            VALUES ('9780441172719', 'Dune', '["Frank Herbert"]');
            """
        )
        conn.commit()
    finally:
        conn.close()

    with SQLiteBookRepository(legacy_db) as migrated:
        existing = migrated.get_book_by_isbn(SECOND_ISBN)
        assert existing is not None
        assert existing.literary_form is None
        assert existing.format is None
        migrated.save_book(
            Book(
                isbn=THIRD_ISBN,
                title="1984",
                authors=["George Orwell"],
                literary_form="novel",
                format="hardcover",
            )
        )
        new_book = migrated.get_book_by_isbn(THIRD_ISBN)
        assert new_book is not None
        assert new_book.literary_form == "novel"
        assert new_book.format == "hardcover"


def test_sqlite_edge_cases_author_filter_earliest_date_and_patch_fields(
    repository: SQLiteBookRepository,
) -> None:
    from src.infrastructure.database import _earliest_publish_date

    # Same-year different-month tie-break picks the earlier date
    assert _earliest_publish_date("1965-08-01", "1965-03-15") == "1965-03-15"
    assert _earliest_publish_date("1965", "1965-08-01") == "1965-08-01"
    assert repository.get_work_for_isbn("not-an-isbn") is None

    book_id = repository.save_book(
        Book(
            isbn=SECOND_ISBN,
            title="Dune",
            authors=["Frank Herbert"],
            literary_form="novel",
            format="paperback",
        )
    )
    with pytest.raises(ValueError, match="Notes must be a string"):
        repository.add_user_book("local", book_id, notes=123)  # type: ignore[arg-type]

    repository.save_user_book("local", book_id, status="to_read", rereads=0)

    # Patch status and rereads directly; reject non-string notes
    patched = repository.patch_user_book("local", SECOND_ISBN, status="reading", rereads=3)
    assert patched is not None
    assert patched.status == "reading"
    assert patched.rereads == 3
    with pytest.raises(ValueError, match="Notes must be a string"):
        repository.patch_user_book("local", SECOND_ISBN, notes=456)  # type: ignore[arg-type]

    # Author filter works and invalid literary_form raises ValueError
    by_author, total_author = repository.query_user_books("local", author="herbert")
    assert total_author == 1
    assert by_author[0].book.isbn == SECOND_ISBN

    with pytest.raises(ValueError, match="Invalid literary form"):
        repository.query_user_books("local", literary_form=",,,")


def test_optional_isbn_insert_query_and_multiple_null_isbns(
    repository: SQLiteBookRepository,
) -> None:
    # Insert multiple ISBN-less books (None, "", and whitespace) without UNIQUE constraint errors
    first_id = repository.save_book(
        Book(
            isbn=None,
            title="Unpublished Manuscript",
            authors=["Ada Lovelace"],
            literary_form="essay",
            format="ebook",
            page_count=120,
            source="manual",
            created_by_user_id="alice",
        )
    )
    second_id = repository.save_book(
        Book(
            isbn="",
            title="Oral History Recording",
            authors=["Studs Terkel"],
            literary_form="biography",
            format="audiobook",
            duration_minutes=615,
            source="manual",
            created_by_user_id="alice",
        )
    )
    third_id = repository.save_book(
        Book(
            isbn="   ",
            title="Pocket Poetry Chapbook",
            authors=["Emily Dickinson"],
            literary_form="poetry",
            format="paperback",
            page_count=48,
            source="manual",
            created_by_user_id="bob",
        )
    )

    assert len({first_id, second_id, third_id}) == 3

    # Verify stored ISBNs are NULL (never empty strings) and round-trip cleanly via get_book_by_id
    first_book = repository.get_book_by_id(first_id)
    second_book = repository.get_book_by_id(second_id)
    third_book = repository.get_book_by_id(third_id)
    assert first_book is not None and first_book.isbn is None
    assert second_book is not None and second_book.isbn is None
    assert third_book is not None and third_book.isbn is None
    assert second_book.format == "audiobook"
    assert second_book.duration_minutes == 615
    assert second_book.literary_form == "biography"
    assert second_book.source == "manual"
    assert second_book.created_by_user_id == "alice"
    assert third_book.created_by_user_id == "bob"

    assert repository.get_book_by_id(0) is None
    assert repository.get_book_by_id(-1) is None
    assert repository.get_book_by_id(True) is None  # type: ignore[arg-type]

    # DB-level CHECK constraint prevents storing empty or whitespace-only ISBN strings
    with pytest.raises(sqlite3.IntegrityError):
        repository._connection.execute(
            "INSERT INTO books_catalog (isbn, title, authors) VALUES ('', 'Bad Empty', '[]')"
        )
    with pytest.raises(sqlite3.IntegrityError):
        repository._connection.execute(
            "INSERT INTO books_catalog (isbn, title, authors) VALUES ('   ', 'Bad Blank', '[]')"
        )

    # Track and query ISBN-less books via user_books, rankings, and FTS5 title search
    repository.save_user_book("alice", first_id, status="completed", rating=5)
    repository.save_user_book("alice", second_id, status="reading", rating=4)
    repository.save_user_book("bob", third_id, status="to_read")

    alice_books = repository.list_user_books("alice")
    assert len(alice_books) == 2
    assert all(record.book.isbn is None for record in alice_books)

    audio_items, audio_total = repository.query_user_books(
        "alice",
        literary_form="biography",
        book_format="audiobook",
    )
    assert audio_total == 1
    assert audio_items[0].book.title == "Oral History Recording"
    assert audio_items[0].book.duration_minutes == 615

    rankings = repository.list_user_work_rankings("alice")
    assert len(rankings) == 2
    assert rankings[0].isbns == []

    fts_hits = repository.search_by_title("Oral History")
    assert len(fts_hits) == 1
    assert fts_hits[0].isbn is None
    assert fts_hits[0].title == "Oral History Recording"

    # Deleting creator user sets books_catalog.created_by_user_id to NULL (ON DELETE SET NULL)
    with repository._connection:
        repository._connection.execute("DELETE FROM users WHERE id = 'bob'")
    reloaded_third = repository.get_book_by_id(third_id)
    assert reloaded_third is not None
    assert reloaded_third.created_by_user_id is None
    assert repository.list_user_books("bob") == []


def test_legacy_sqlite_migration_makes_isbn_nullable_moves_literary_form_and_rebuilds_fts5(
    tmp_path: Path,
) -> None:
    legacy_db = tmp_path / "legacy_pre_optional_isbn.db"
    conn = sqlite3.connect(legacy_db)
    try:
        conn.executescript(
            """
            CREATE TABLE works (
                id INTEGER PRIMARY KEY,
                external_key TEXT UNIQUE,
                match_key TEXT NOT NULL DEFAULT '',
                canonical_title TEXT NOT NULL,
                authors TEXT NOT NULL,
                genres TEXT NOT NULL DEFAULT '[]',
                first_publish_date TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE books_catalog (
                id INTEGER PRIMARY KEY,
                isbn TEXT NOT NULL UNIQUE,
                work_id INTEGER REFERENCES works(id),
                title TEXT NOT NULL,
                authors TEXT NOT NULL,
                genres TEXT,
                publish_date TEXT,
                literary_form TEXT,
                format TEXT CHECK (
                    format IS NULL OR format IN (
                        'Paperback', 'Hardcover', 'E-book', 'Audiobook', 'Other'
                    )
                ),
                language TEXT,
                publisher TEXT,
                cover_url TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE user_books (
                id INTEGER PRIMARY KEY,
                user_id TEXT NOT NULL,
                book_id INTEGER NOT NULL REFERENCES books_catalog(id) ON DELETE CASCADE,
                status TEXT NOT NULL DEFAULT 'to_read',
                rating INTEGER CHECK (rating IS NULL OR (rating BETWEEN 1 AND 5)),
                rereads INTEGER NOT NULL DEFAULT 0 CHECK (rereads >= 0),
                notes TEXT,
                read_date TEXT
            );
            CREATE VIRTUAL TABLE books_catalog_fts
            USING fts5(title, content='books_catalog', content_rowid='id');
            CREATE TRIGGER books_catalog_ai AFTER INSERT ON books_catalog BEGIN
                INSERT INTO books_catalog_fts(rowid, title) VALUES (new.id, new.title);
            END;

            INSERT INTO works (id, external_key, match_key, canonical_title, authors, genres)
            VALUES (
                1,
                'openlibrary:/works/OL893415W',
                'dune|frank herbert',
                'Dune',
                '["Frank Herbert"]',
                '["Science Fiction"]'
            );
            INSERT INTO books_catalog (
                id, isbn, work_id, title, authors, genres, literary_form, format, language
            )
            VALUES (
                1,
                '9780441172719',
                1,
                'Dune Legacy Edition',
                '["Frank Herbert"]',
                '["Science Fiction"]',
                'Short Stories',
                'Hardcover',
                'en'
            );
            INSERT INTO user_books (user_id, book_id, status, rating, rereads)
            VALUES ('local', 1, 'completed', 5, 1);
            """
        )
        conn.commit()
    finally:
        conn.close()

    # First open runs the full table-recreation migration + FTS5 rebuild
    with SQLiteBookRepository(legacy_db) as repo:
        # Schema inspection: isbn is nullable, literary_form moved to works
        catalog_cols = {
            row["name"]: row
            for row in repo._connection.execute("PRAGMA table_info(books_catalog)").fetchall()
        }
        assert catalog_cols["isbn"]["notnull"] == 0
        assert "literary_form" not in catalog_cols
        assert {"format", "page_count", "duration_minutes", "source", "created_by_user_id"} <= set(
            catalog_cols
        )

        # Foreign key check passes cleanly
        assert repo._connection.execute("PRAGMA foreign_key_check").fetchall() == []

        # Migrated user exists with self_hosted tier
        user_row = repo._connection.execute(
            "SELECT id, tier FROM users WHERE id = 'local'"
        ).fetchone()
        assert user_row is not None
        assert user_row["tier"] == "self_hosted"

        # Migrated values normalized to lowercase enums; literary_form lives on works
        migrated_book = repo.get_book_by_isbn(SECOND_ISBN)
        assert migrated_book is not None
        assert migrated_book.format == "hardcover"
        assert migrated_book.literary_form == "short_stories"
        migrated_work = repo.get_work_for_isbn(SECOND_ISBN)
        assert migrated_work is not None
        assert migrated_work.literary_form == "short_stories"

        # FTS5 title search works immediately after table recreation & rebuild
        fts_legacy = repo.search_by_title("Legacy Edition")
        assert [b.isbn for b in fts_legacy] == [SECOND_ISBN]

        # New ISBN-less books can be inserted and found via FTS5 immediately after migration
        manual_id = repo.save_book(
            Book(
                isbn=None,
                title="Post Migration Zine",
                authors=["Local Writer"],
                literary_form="essay",
                format="other",
                source="manual",
                created_by_user_id="local",
            )
        )
        assert manual_id > 1
        fts_new = repo.search_by_title("Migration Zine")
        assert len(fts_new) == 1
        assert fts_new[0].isbn is None

        # ON DELETE RESTRICT is enforced on user_books.book_id after migration
        with pytest.raises(sqlite3.IntegrityError):
            repo._connection.execute("DELETE FROM books_catalog WHERE id = 1")

        # UNIQUE(user_id, book_id) is enforced on user_books after migration
        with pytest.raises(sqlite3.IntegrityError):
            repo._connection.execute(
                "INSERT INTO user_books (user_id, book_id, status) VALUES ('local', 1, 'reading')"
            )

    # Re-opening is completely idempotent and preserves all data + FTS5 index
    with SQLiteBookRepository(legacy_db) as reopened:
        assert [b.isbn for b in reopened.search_by_title("Legacy Edition")] == [SECOND_ISBN]
        assert len(reopened.search_by_title("Migration Zine")) == 1
        assert len(reopened.list_user_books("local")) == 1


def test_sqlite_migrates_legacy_five_point_ratings_to_ten_point_scale_idempotently(
    tmp_path: Path,
) -> None:
    legacy_db = tmp_path / "legacy_five_star.db"
    with sqlite3.connect(legacy_db) as conn:
        conn.executescript(
            """
            CREATE TABLE users (
                id TEXT PRIMARY KEY,
                email TEXT UNIQUE,
                password_hash TEXT,
                tier TEXT NOT NULL DEFAULT 'self_hosted'
                    CHECK (tier IN ('free', 'pro', 'self_hosted')),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO users (id, tier) VALUES ('local', 'self_hosted');

            CREATE TABLE works (
                id INTEGER PRIMARY KEY,
                external_key TEXT UNIQUE,
                match_key TEXT NOT NULL DEFAULT '',
                canonical_title TEXT NOT NULL,
                authors TEXT NOT NULL DEFAULT '[]',
                genres TEXT NOT NULL DEFAULT '[]',
                first_publish_date TEXT,
                literary_form TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO works (id, match_key, canonical_title) VALUES (1, 'a', 'Book A');
            INSERT INTO works (id, match_key, canonical_title) VALUES (2, 'b', 'Book B');
            INSERT INTO works (id, match_key, canonical_title) VALUES (3, 'c', 'Book C');

            CREATE TABLE books_catalog (
                id INTEGER PRIMARY KEY,
                isbn TEXT UNIQUE CHECK (isbn IS NULL OR LENGTH(TRIM(isbn)) > 0),
                work_id INTEGER REFERENCES works(id),
                title TEXT NOT NULL,
                authors TEXT NOT NULL,
                genres TEXT,
                publish_date TEXT,
                format TEXT,
                page_count INTEGER,
                duration_minutes INTEGER,
                language TEXT,
                publisher TEXT,
                cover_url TEXT,
                source TEXT NOT NULL DEFAULT 'manual',
                created_by_user_id TEXT REFERENCES users(id) ON DELETE SET NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO books_catalog (id, isbn, work_id, title, authors)
            VALUES (1, '9780441172719', 1, 'Book A', '["Author A"]');
            INSERT INTO books_catalog (id, isbn, work_id, title, authors)
            VALUES (2, '9780044403371', 2, 'Book B', '["Author B"]');
            INSERT INTO books_catalog (id, isbn, work_id, title, authors)
            VALUES (3, '9780261103573', 3, 'Book C', '["Author C"]');

            CREATE TABLE user_books (
                id INTEGER PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                book_id INTEGER NOT NULL REFERENCES books_catalog(id) ON DELETE RESTRICT,
                status TEXT NOT NULL DEFAULT 'to_read',
                rating INTEGER CHECK (rating IS NULL OR (rating BETWEEN 1 AND 5)),
                rereads INTEGER NOT NULL DEFAULT 0 CHECK (rereads >= 0),
                notes TEXT,
                read_date TEXT,
                UNIQUE(user_id, book_id)
            );
            INSERT INTO user_books (user_id, book_id, status, rating)
            VALUES ('local', 1, 'completed', 5);
            INSERT INTO user_books (user_id, book_id, status, rating)
            VALUES ('local', 2, 'completed', 3);
            INSERT INTO user_books (user_id, book_id, status, rating)
            VALUES ('local', 3, 'to_read', NULL);
            """
        )

    with SQLiteBookRepository(legacy_db) as repo:
        first_ratings = {
            record.book.isbn: record.rating for record in repo.list_user_books("local")
        }
        assert first_ratings == {
            "9780441172719": 10,
            "9780044403371": 6,
            "9780261103573": None,
        }

        # New 0 and 9 (4.5★) values persist cleanly after migration
        repo.save_user_book("local", 3, status="abandoned", rating=0)
        repo.save_user_book("local", 2, status="completed", rating=9)

    # Re-opening must NOT rescale ratings a second time
    with SQLiteBookRepository(legacy_db) as reopened:
        second_ratings = {
            record.book.isbn: record.rating for record in reopened.list_user_books("local")
        }
        assert second_ratings == {
            "9780441172719": 10,
            "9780044403371": 9,
            "9780261103573": 0,
        }


def test_sqlite_user_book_by_id_crud_and_user_isolation() -> None:
    with SQLiteBookRepository(":memory:") as repo:
        book_id = repo.save_book(
            Book(
                isbn=None,
                title="Local Indie Zine",
                authors=["Jane Doe"],
                source="manual",
                created_by_user_id="alice",
            )
        )
        record_id = repo.save_user_book(
            "alice",
            book_id,
            status="to_read",
            rating=None,
            rereads=0,
            notes="Initial note",
        )

        # Invalid record IDs return None/False safely
        assert repo.get_user_book_by_id("alice", 0) is None
        assert repo.get_user_book_by_id("alice", -5) is None
        assert repo.get_user_book_by_id("alice", True) is None  # type: ignore[arg-type]
        assert repo.delete_user_book_by_id("alice", 0) is False

        # Owner can read, PUT, PATCH, and DELETE by ID
        loaded = repo.get_user_book_by_id("alice", record_id)
        assert loaded is not None
        assert loaded.id == record_id
        assert loaded.book.isbn is None
        assert loaded.book.created_by_user_id == "alice"

        # Another user cannot read, update, patch, or delete Alice's record
        assert repo.get_user_book_by_id("bob", record_id) is None
        assert repo.update_user_book_by_id("bob", record_id, status="completed") is None
        assert repo.patch_user_book_by_id("bob", record_id, rating=10) is None
        assert repo.delete_user_book_by_id("bob", record_id) is False

        updated = repo.update_user_book_by_id(
            "alice",
            record_id,
            status="completed",
            rating=8,
            rereads=1,
            notes="Finished!",
            read_date="2025-10-01",
        )
        assert updated is not None
        assert updated.status == "completed"
        assert updated.rating == 8
        assert updated.rereads == 1
        assert updated.notes == "Finished!"
        assert updated.read_date == "2025-10-01"

        patched = repo.patch_user_book_by_id("alice", record_id, rating=9, notes=None)
        assert patched is not None
        assert patched.status == "completed"
        assert patched.rating == 9
        assert patched.rereads == 1
        assert patched.notes is None

        # Empty patch returns current record unchanged
        noop = repo.patch_user_book_by_id("alice", record_id)
        assert noop == patched

        assert repo.delete_user_book_by_id("alice", record_id) is True
        assert repo.delete_user_book_by_id("alice", record_id) is False
        assert repo.get_user_book_by_id("alice", record_id) is None


def test_sqlite_query_user_books_matches_isbn_in_q() -> None:
    with SQLiteBookRepository(":memory:") as repo:
        dune_id = repo.save_book(
            Book(isbn="9780441172719", title="Dune", authors=["Frank Herbert"])
        )
        zine_id = repo.save_book(
            Book(isbn=None, title="Zine 978", authors=["Local Author"], source="manual")
        )
        repo.save_user_book("local", dune_id, status="completed")
        repo.save_user_book("local", zine_id, status="to_read")

        # Full ISBN-13, ISBN-10, and hyphenated ISBN-10 all match Dune
        for query in ("9780441172719", "0441172717", "0-441-17271-7", "978-0-441-17271-9"):
            items, total = repo.query_user_books("local", q=query)
            assert total == 1
            assert [item.book.isbn for item in items] == ["9780441172719"]

        # 4+ ASCII digit prefixes match ISBN fragment without matching unrelated books
        for prefix in ("9780", "9780441"):
            prefix_items, prefix_total = repo.query_user_books("local", q=prefix)
            assert prefix_total == 1
            assert [item.book.isbn for item in prefix_items] == ["9780441172719"]

        # Short (<4) digit strings do NOT trigger ISBN substring fallback, only title/author match
        for title_digits in ("9", "97", "978"):
            title_items, title_total = repo.query_user_books("local", q=title_digits)
            assert title_total == 1
            assert [item.book.title for item in title_items] == ["Zine 978"]

        for short_or_non_ascii in ("044", "441", "٩٧٨٠"):
            miss_items, miss_total = repo.query_user_books("local", q=short_or_non_ascii)
            assert miss_total == 0
            assert miss_items == []


def test_sqlite_works_visibility_isolates_private_manual_editions() -> None:
    with SQLiteBookRepository(":memory:") as repo:
        # Public catalog book (created_by_user_id=None) tracked by Bob
        public_dune_id = repo.save_book(
            Book(
                isbn=SECOND_ISBN,
                title="Dune",
                authors=["Frank Herbert"],
                work_id="/works/OL893415W",
                source="open_library",
            )
        )
        repo.save_user_book("bob", public_dune_id, status="completed", rating=8)

        # Alice creates a private manual edition sharing the Dune work (same title+author match_key)
        alice_dune_zine_id = repo.save_book(
            Book(
                isbn=None,
                title="Dune",
                authors=["Frank Herbert"],
                format="other",
                source="manual",
                created_by_user_id="alice",
            )
        )
        repo.save_user_book("alice", alice_dune_zine_id, status="reading")

        # Alice also creates a completely private-only work
        alice_private_book_id = repo.save_book(
            Book(
                isbn=None,
                title="Alice Secret Diary",
                authors=["Alice"],
                format="other",
                source="manual",
                created_by_user_id="alice",
            )
        )
        repo.save_user_book("alice", alice_private_book_id, status="to_read")

        dune_work = repo.get_work_for_isbn(SECOND_ISBN)
        assert dune_work is not None
        alice_works, alice_total = repo.query_works(user_id="alice")
        assert alice_total == 2
        private_work = next(w for w in alice_works if w.canonical_title == "Alice Secret Diary")

        # Bob sees only the public Dune work, never Alice's private-only work
        bob_works, bob_total = repo.query_works(user_id="bob")
        assert bob_total == 1
        assert [w.id for w in bob_works] == [dune_work.id]

        # On shared Dune work: Alice sees public + private; Bob sees only public
        alice_dune_editions = repo.get_work_editions(dune_work.id, user_id="alice")
        assert len(alice_dune_editions) == 2
        bob_dune_editions = repo.get_work_editions(dune_work.id, user_id="bob")
        assert len(bob_dune_editions) == 1
        assert bob_dune_editions[0].isbn == SECOND_ISBN

        # On Alice's private-only work, Alice sees her edition, Bob sees nothing
        assert len(repo.get_work_editions(private_work.id, user_id="alice")) == 1
        assert repo.get_work_editions(private_work.id, user_id="bob") == []

        # Bob's rankings edition_count excludes Alice's private edition of Dune
        bob_rankings = repo.list_user_work_rankings("bob")
        assert len(bob_rankings) == 1
        assert bob_rankings[0].edition_count == 1
        bob_paged_rankings, bob_rank_total = repo.query_user_work_rankings("bob")
        assert bob_rank_total == 1
        assert bob_paged_rankings[0].edition_count == 1

        # Alice's rankings edition_count includes both public Dune and her own private edition
        alice_rankings, alice_rank_total = repo.query_user_work_rankings("alice")
        assert alice_rank_total == 2
        by_title = {r.work.canonical_title: r for r in alice_rankings}
        assert by_title["Dune"].edition_count == 2
        assert by_title["Alice Secret Diary"].edition_count == 1


def test_sqlite_list_user_analytics_entries_scoping_and_metadata() -> None:
    with SQLiteBookRepository(":memory:") as repo:
        dune_pb_id = repo.save_book(
            Book(
                isbn=SECOND_ISBN,
                title="Dune",
                authors=["Frank Herbert"],
                genres=["Science Fiction"],
                work_id="/works/OL893415W",
                literary_form="novel",
                format="paperback",
                page_count=412,
                language="en",
                source="open_library",
            )
        )
        alice_zine_id = repo.save_book(
            Book(
                isbn=None,
                title="Alice Audio Essay",
                authors=["Alice"],
                genres=["Technology"],
                literary_form="essay",
                format="audiobook",
                duration_minutes=95,
                language="en",
                source="manual",
                created_by_user_id="alice",
            )
        )
        repo.save_user_book(
            "alice",
            dune_pb_id,
            status="completed",
            rating=10,
            rereads=2,
            read_date="2025-04-10",
        )
        repo.save_user_book(
            "alice",
            alice_zine_id,
            status="completed",
            rating=8,
            rereads=0,
            read_date="2025",
        )
        repo.save_user_book("bob", dune_pb_id, status="to_read")

        alice_entries = repo.list_user_analytics_entries("alice")
        assert len(alice_entries) == 2
        assert alice_entries[0].work_title == "Dune"
        assert alice_entries[0].work_id is not None
        assert alice_entries[0].page_count == 412
        assert alice_entries[0].rereads == 2
        assert alice_entries[1].work_title == "Alice Audio Essay"
        assert alice_entries[1].duration_minutes == 95
        assert alice_entries[1].book_format == "audiobook"
        assert alice_entries[1].work_literary_form == "essay"

        bob_entries = repo.list_user_analytics_entries("bob")
        assert len(bob_entries) == 1
        assert bob_entries[0].work_title == "Dune"
        assert bob_entries[0].status == "to_read"


def test_sqlite_patch_book_edition_by_record_id() -> None:
    with SQLiteBookRepository(":memory:") as repo:
        book_id = repo.save_book(
            Book(
                isbn="9781451673319",
                title="Fahrenheit 451",
                authors=["Ray Bradbury"],
                genres=["Science Fiction", "Fiction"],
                source="open_library",
            )
        )
        record_id = repo.save_user_book("alice", book_id, status="completed", rating=9)

        # Updating edition attributes normalizes language/genres and syncs parent work
        updated = repo.patch_book_edition_by_record_id(
            "alice",
            record_id,
            book_format="paperback",
            language="Spanish",
            page_count=176,
            publisher="  Debolsillo  ",
            publish_date="2018",
            cover_url="https://example.com/f451-es.jpg",
            literary_form="novel",
            genres=["Classics", "Science Fiction"],
        )
        assert updated is not None
        assert updated.book.title == "Fahrenheit 451"
        assert updated.book.format == "paperback"
        assert updated.book.language == "es"
        assert updated.book.page_count == 176
        assert updated.book.publisher == "Debolsillo"
        assert updated.book.publish_date == "2018"
        assert updated.book.cover_url == "https://example.com/f451-es.jpg"
        assert updated.book.literary_form == "novel"
        assert updated.book.genres == ["Classics", "Science Fiction"]

        work = repo.get_work_for_isbn("9781451673319")
        assert work is not None
        assert work.literary_form == "novel"
        assert work.genres == ["Classics", "Science Fiction"]

        # Clearing nullable fields works without touching omitted fields
        cleared = repo.patch_book_edition_by_record_id(
            "alice",
            record_id,
            cover_url=None,
            genres=["Classics"],
        )
        assert cleared is not None
        assert cleared.book.cover_url is None
        assert cleared.book.format == "paperback"
        assert cleared.book.language == "es"
        assert cleared.book.genres == ["Classics"]

        refreshed_work = repo.get_work_for_isbn("9781451673319")
        assert refreshed_work is not None
        assert refreshed_work.genres == ["Classics"]

        # Another user cannot modify Alice's tracked record
        assert repo.patch_book_edition_by_record_id("bob", record_id, book_format="ebook") is None
        assert repo.patch_book_edition_by_record_id("alice", 0, book_format="ebook") is None
        assert repo.patch_book_edition_by_record_id("alice", 9999, book_format="ebook") is None

        # Unsafe cover URL scheme rejected at repository layer too
        with pytest.raises(ValueError, match="http:// or https://"):
            repo.patch_book_edition_by_record_id(
                "alice", record_id, cover_url="javascript:alert(1)"
            )


def test_sqlite_get_work_editions_tracked_only() -> None:
    with SQLiteBookRepository(":memory:") as repo:
        ed1_id = repo.save_book(
            Book(
                isbn="9781451673319",
                title="Fahrenheit 451",
                authors=["Ray Bradbury"],
                work_id="openlibrary:/works/OL103123W",
                language="en",
                source="open_library",
            )
        )
        ed2_id = repo.save_book(
            Book(
                isbn="9788490321478",
                title="Fahrenheit 451",
                authors=["Ray Bradbury"],
                work_id="openlibrary:/works/OL103123W",
                language="es",
                source="open_library",
            )
        )
        repo.save_user_book("alice", ed1_id, status="completed")
        repo.save_user_book("bob", ed2_id, status="to_read")
        work = repo.get_work_for_isbn("9781451673319")
        assert work is not None

        assert [
            b.isbn for b in repo.get_work_editions(work.id, user_id="alice", tracked_only=True)
        ] == ["9781451673319"]
        assert [
            b.isbn for b in repo.get_work_editions(work.id, user_id="bob", tracked_only=True)
        ] == ["9788490321478"]
        assert len(repo.get_work_editions(work.id, user_id="alice", tracked_only=False)) == 2

        with pytest.raises(ValueError, match="tracked_only requires user_id"):
            repo.get_work_editions(work.id, tracked_only=True)


def test_sqlite_reading_sessions_crud_promotion_progress_cascade_and_isolation() -> None:
    with SQLiteBookRepository(":memory:") as repo:
        book_id = repo.save_book(
            Book(
                isbn="9780441172719",
                title="Dune",
                authors=["Frank Herbert"],
                format="paperback",
                page_count=400,
                source="manual",
            )
        )
        alice_record_id = repo.save_user_book("alice", book_id, status="to_read")
        bob_record_id = repo.save_user_book("bob", book_id, status="reading")

        # No sessions yet -> progress is None
        initial = repo.get_user_book_by_id("alice", alice_record_id)
        assert initial is not None
        assert initial.status == "to_read"
        assert initial.progress is None

        # First session auto-promotes to_read -> reading and computes progress
        first_res = repo.add_reading_session(
            "alice",
            alice_record_id,
            session_date="2026-05-10",
            pages_read=80,
            current_page=80,
            duration_minutes=60,
            current_chapter="Chapter 3",
            notes="Strong opening",
        )
        assert first_res is not None
        session1, updated1 = first_res
        assert session1.user_book_id == alice_record_id
        assert session1.session_date == "2026-05-10"
        assert session1.pages_read == 80
        assert session1.current_page == 80
        assert session1.duration_minutes == 60
        assert session1.current_chapter == "Chapter 3"
        assert session1.notes == "Strong opening"
        assert updated1.status == "reading"
        assert updated1.progress is not None
        assert updated1.progress.session_count == 1
        assert updated1.progress.latest_page == 80
        assert updated1.progress.latest_chapter == "Chapter 3"
        assert updated1.progress.total_pages_logged == 80
        assert updated1.progress.total_minutes_logged == 60
        assert updated1.progress.last_session_date == "2026-05-10"
        assert updated1.progress.progress_percent == 20.0

        # Second session on a later date updates progress totals and latest markers
        second_res = repo.add_reading_session(
            "alice",
            alice_record_id,
            session_date="2026-05-12",
            pages_read=120,
            current_page=200,
            duration_minutes=90,
            current_chapter="Chapter 8",
        )
        assert second_res is not None
        session2, updated2 = second_res
        assert updated2.progress is not None
        assert updated2.progress.session_count == 2
        assert updated2.progress.latest_page == 200
        assert updated2.progress.latest_chapter == "Chapter 8"
        assert updated2.progress.total_pages_logged == 200
        assert updated2.progress.total_minutes_logged == 150
        assert updated2.progress.last_session_date == "2026-05-12"
        assert updated2.progress.progress_percent == 50.0

        # List returns newest date first (session_date DESC, id DESC)
        listed = repo.list_reading_sessions("alice", alice_record_id)
        assert listed is not None
        sessions, record = listed
        assert [s.id for s in sessions] == [session2.id, session1.id]
        assert record.progress == updated2.progress

        # query_user_books also populates progress in the single query
        queried, total = repo.query_user_books("alice", status="reading")
        assert total == 1
        assert queried[0].progress is not None
        assert queried[0].progress.progress_percent == 50.0

        # Multi-user isolation: bob cannot view, add to, or delete alice's sessions
        assert repo.list_reading_sessions("bob", alice_record_id) is None
        assert (
            repo.add_reading_session(
                "bob", alice_record_id, session_date="2026-05-13", pages_read=10
            )
            is None
        )
        assert repo.delete_reading_session("bob", alice_record_id, session2.id) is False
        assert repo.delete_reading_session("alice", bob_record_id, session2.id) is False

        # Delete session2 -> progress falls back to session1
        assert repo.delete_reading_session("alice", alice_record_id, session2.id) is True
        assert repo.delete_reading_session("alice", alice_record_id, session2.id) is False
        after_delete = repo.get_user_book_by_id("alice", alice_record_id)
        assert after_delete is not None
        assert after_delete.progress is not None
        assert after_delete.progress.session_count == 1
        assert after_delete.progress.latest_page == 80
        assert after_delete.progress.progress_percent == 20.0

        # Deleting parent user_books row cascades and removes reading_sessions
        assert repo.delete_user_book_by_id("alice", alice_record_id) is True
        remaining_rows = repo._connection.execute(
            "SELECT COUNT(*) AS cnt FROM reading_sessions WHERE user_book_id = ?",
            (alice_record_id,),
        ).fetchone()
        assert int(remaining_rows["cnt"]) == 0


def test_sqlite_series_distinct_external_keys_do_not_collapse_and_fts_strips_nul() -> None:
    with SQLiteBookRepository(":memory:") as repo:
        # Two distinct installments sharing the same pre-colon title prefix & author
        # must NEVER collapse into one work when they carry distinct external_keys.
        repo.save_book(
            Book(
                isbn="9780261102354",
                title="The Lord of the Rings: The Fellowship of the Ring",
                authors=["J. R. R. Tolkien"],
                work_id="/works/OL14933414W",
                source="open_library",
            )
        )
        repo.save_book(
            Book(
                isbn="9780261102361",
                title="The Lord of the Rings: The Two Towers",
                authors=["J. R. R. Tolkien"],
                work_id="/works/OL14933415W",
                source="open_library",
            )
        )
        w1 = repo.get_work_for_isbn("9780261102354")
        w2 = repo.get_work_for_isbn("9780261102361")
        assert w1 is not None and w2 is not None
        assert w1.id != w2.id

        # Retroactive normalize_catalog must ALSO keep distinct external_key works separate.
        summary = repo.normalize_catalog()
        assert summary.works_merged == 0
        assert len(repo.list_works()) == 2

        # NUL bytes in search_by_title do not crash FTS5.
        assert repo.search_by_title("Lord\x00") != []
        assert repo.search_by_title("\x00") == []
