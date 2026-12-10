import sqlite3
from collections.abc import Iterator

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
        repository.add_user_book(user_id="local", book_id=book_id, rating=6)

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
