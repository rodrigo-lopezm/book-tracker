import csv
import io
import time

import pytest

from src.core.csv_migration import (
    EXPORT_CSV_HEADERS,
    MAX_AUTHOR_NAME_LENGTH,
    MAX_AUTHORS_COUNT,
    MAX_CSV_BYTES,
    MAX_CSV_ROWS,
    MAX_PUBLISHER_LENGTH,
    MAX_TITLE_LENGTH,
    _clean_notes,
    build_existing_lookup,
    export_books_to_csv,
    match_existing_record,
    parse_books_csv,
    sanitize_csv_cell,
)
from src.core.models import Book, UserBook
from src.core.validators import MAX_NOTES_LENGTH, MAX_REREADS


def _make_user_book(
    record_id: int = 1,
    *,
    isbn: str | None = "9780441172719",
    title: str = "Dune",
    authors: list[str | None] | None = None,
    status: str = "completed",
    rating: int | None = 9,
    rereads: int = 1,
    notes: str | None = "A classic.",
    read_date: str | None = "2024-05-12",
    publisher: str | None = "Ace Books",
    publish_date: str | None = "1965",
    book_format: str | None = "paperback",
    page_count: int | None = 688,
    duration_minutes: int | None = None,
    language: str | None = "en",
    literary_form: str | None = "novel",
    genres: list[str] | None = None,
    cover_url: str | None = "https://covers.example.com/dune.jpg",
) -> UserBook:
    return UserBook(
        id=record_id,
        user_id="user-1",
        book=Book(
            isbn=isbn,
            title=title,
            authors=authors if authors is not None else ["Frank Herbert"],
            genres=genres if genres is not None else ["Science Fiction"],
            publish_date=publish_date,
            cover_url=cover_url,
            literary_form=literary_form,
            format=book_format,
            language=language,
            publisher=publisher,
            page_count=page_count,
            duration_minutes=duration_minutes,
            source="manual",
        ),
        status=status,
        rating=rating,
        rereads=rereads,
        notes=notes,
        read_date=read_date,
    )


def test_parse_goodreads_csv_excel_isbns_shelves_and_review_cleanup() -> None:
    csv_text = (
        "\ufeffTitle,Author,Additional Authors,ISBN,ISBN13,My Rating,Publisher,Binding,"
        "Number of Pages,Year Published,Date Read,Bookshelves,Exclusive Shelf,My Review,"
        "Read Count\n"
        '"Dune","Herbert, Frank","Jane Doe","=""0441172717""","=""9780441172719""",5,'
        '"Ace Books","Mass Market Paperback",688,1965,2024/05/12,"read, favorites, book-club",'
        '"read","Amazing &amp; timeless!<br/><b>Must read</b><br>Second line.",3\n'
        '"No ISBN Book","Alex Reader","","=""""","=""""",0,"","",0,2020,"","","to-read","",0\n'
    )

    result = parse_books_csv(csv_text)

    assert result.detected_format == "goodreads"
    assert result.total_rows == 2
    assert result.invalid_rows == ()
    assert result.ignored_custom_shelves_count == 2

    first = result.rows[0]
    assert first.row_number == 2
    assert first.title == "Dune"
    assert first.authors == ("Frank Herbert", "Jane Doe")
    assert first.isbn == "9780441172719"
    assert first.raw_isbn == "9780441172719"
    assert first.status == "completed"
    assert first.rating == 10
    assert first.rereads == 2
    assert first.read_date == "2024-05-12"
    assert first.publisher == "Ace Books"
    assert first.publish_date == "1965"
    assert first.book_format == "paperback"
    assert first.page_count == 688
    assert first.notes == "Amazing & timeless!\nMust read\nSecond line."
    assert first.warnings == ()
    assert first.match_key == "dune|frank herbert"

    second = result.rows[1]
    assert second.isbn is None
    assert second.raw_isbn is None
    assert second.status == "to_read"
    assert second.rating is None
    assert second.rereads == 0
    assert second.page_count is None
    assert second.warnings == ()


def test_parse_goodreads_falls_back_to_isbn10_when_isbn13_empty() -> None:
    csv_text = (
        "Title,Author,ISBN,ISBN13,Exclusive Shelf\n"
        'Dune,Frank Herbert,"=""0441172717""","=""""",read\n'
    )

    result = parse_books_csv(csv_text)
    assert len(result.rows) == 1
    assert result.rows[0].isbn == "9780441172719"
    assert result.rows[0].raw_isbn == "0441172717"
    assert result.rows[0].warnings == ()


def test_parse_storygraph_csv_formats_quarter_stars_and_date_ranges() -> None:
    csv_text = (
        "Title,Authors,ISBN/UID,Format,Read Status,Last Date Read,Dates Read,"
        "Read Count,Star Rating,Review,Tags\n"
        '"Audio Saga","Alex Reader, Sam Writer",9780441172719,audio,finished,'
        ',2024/01/01-2024/01/10,2,3.25,"Great &quot;narration&quot;<br />Loved it","sci-fi, fav"\n'
        '"Ebook Tale","Jane Doe",B08INVALID,digital,currently-reading,,,1,3.75,"",""\n'
        '"Up Next Book","John Smith",,paperback,up next,,,0,0,"",""\n'
    )

    result = parse_books_csv(csv_text)

    assert result.detected_format == "storygraph"
    assert result.total_rows == 3
    assert result.ignored_custom_shelves_count == 2

    audio = result.rows[0]
    assert audio.authors == ("Alex Reader", "Sam Writer")
    assert audio.book_format == "audiobook"
    assert audio.status == "completed"
    assert audio.read_date == "2024-01-10"
    assert audio.rereads == 1
    assert audio.rating == 6
    assert audio.notes == 'Great "narration"\nLoved it'
    assert any("3.25" in warning for warning in audio.warnings)

    ebook = result.rows[1]
    assert ebook.isbn is None
    assert ebook.raw_isbn == "B08INVALID"
    assert ebook.book_format == "ebook"
    assert ebook.status == "reading"
    assert ebook.rereads == 1
    assert ebook.rating == 8
    assert any("ISBN" in warning for warning in ebook.warnings)
    assert any("3.75" in warning for warning in ebook.warnings)

    up_next = result.rows[2]
    assert up_next.status == "to_read"
    assert up_next.rating is None
    assert up_next.rereads == 0


def test_parse_storygraph_iso_date_range_with_hyphens() -> None:
    csv_text = (
        "Title,Authors,Read Status,Dates Read\nRange Book,Alex Reader,read,2024-02-01-2024-02-14\n"
    )
    result = parse_books_csv(csv_text)
    assert result.rows[0].read_date == "2024-02-14"


def test_parse_statuses_unknown_shelf_fallback_and_missing_title_invalid_row() -> None:
    csv_text = (
        "Title,Author,Exclusive Shelf,Date Read,Read Count\n"
        "Shelf Read,Alex Reader,loaned-out,2024-03-01,0\n"
        "Shelf Count,Alex Reader,custom-backlog,,2\n"
        "Shelf Unread,Alex Reader,wishlist-2026,,0\n"
        "Abandoned Book,Alex Reader,did-not-finish,,0\n"
        "DNF Book,Alex Reader,dnf,,0\n"
        ",Alex Reader,to-read,,0\n"
    )

    result = parse_books_csv(csv_text)
    assert result.detected_format == "goodreads"
    assert result.total_rows == 6
    assert result.ignored_custom_shelves_count == 3
    assert len(result.invalid_rows) == 1
    assert result.invalid_rows[0].row_number == 7
    assert result.invalid_rows[0].title is None

    statuses = {row.title: row.status for row in result.rows}
    assert statuses == {
        "Shelf Read": "completed",
        "Shelf Count": "completed",
        "Shelf Unread": "to_read",
        "Abandoned Book": "abandoned",
        "DNF Book": "abandoned",
    }
    assert result.rows[0].rereads == 0
    assert result.rows[1].rereads == 1


def test_parse_generic_csv_validation_warnings_and_truncation() -> None:
    long_note = "a" * (MAX_NOTES_LENGTH + 50)
    csv_text = (
        "Title,Author,Status,Rating,Notes,Date Read,Pages,Duration Minutes,Cover URL,Genres\n"
        f'"Edge Book","Jane Doe",reading,4.5,"{long_note}",not-a-date,200000,2000000,'
        '"javascript:alert(1)","Fiction, Science Fiction"\n'
    )

    result = parse_books_csv(csv_text)
    assert result.detected_format == "generic"
    row = result.rows[0]
    assert row.status == "reading"
    assert row.rating == 9
    assert row.notes is not None and len(row.notes) == MAX_NOTES_LENGTH
    assert row.read_date is None
    assert row.page_count is None
    assert row.duration_minutes is None
    assert row.cover_url is None
    assert row.genres == ("Fiction", "Science Fiction")
    assert any("truncated" in w.lower() for w in row.warnings)
    assert any("date" in w.lower() for w in row.warnings)
    assert any("page count" in w.lower() for w in row.warnings)
    assert any("duration" in w.lower() for w in row.warnings)
    assert any("cover" in w.lower() for w in row.warnings)


def test_parse_rereads_clamped_to_max() -> None:
    csv_text = (
        "Title,Author,Exclusive Shelf,Read Count\n"
        f"Clamp Book,Alex Reader,completed,{MAX_REREADS + 20}\n"
    )
    result = parse_books_csv(csv_text)
    assert result.rows[0].rereads == MAX_REREADS
    assert any("Clamped" in w for w in result.rows[0].warnings)


def test_export_and_leafline_round_trip_is_lossless() -> None:
    records = [
        _make_user_book(
            1,
            isbn="9780441172719",
            title="Dune",
            authors=["Frank Herbert", "Jane Doe"],
            status="completed",
            rating=9,
            rereads=2,
            notes="First line\nSecond line",
            read_date="2024-05-12",
            publisher="Ace Books",
            publish_date="1965-08",
            book_format="audiobook",
            page_count=688,
            duration_minutes=1260,
            language="en",
            literary_form="novel",
            genres=["Science Fiction", "Fiction"],
            cover_url="https://covers.example.com/dune.jpg",
        ),
        _make_user_book(
            2,
            isbn=None,
            title="Zero Rated Draft",
            authors=["Alex Reader"],
            status="abandoned",
            rating=0,
            rereads=0,
            notes=None,
            read_date=None,
            publisher=None,
            publish_date=None,
            book_format="ebook",
            page_count=None,
            duration_minutes=None,
            language="es",
            literary_form="essay",
            genres=["Non-Fiction"],
            cover_url=None,
        ),
        _make_user_book(
            3,
            isbn="0441172717",
            title="Unrated Book",
            authors=["Sam Writer"],
            status="to_read",
            rating=None,
            rereads=0,
            notes=None,
            read_date=None,
            book_format=None,
            page_count=None,
            duration_minutes=None,
            language=None,
            literary_form=None,
            genres=[],
            cover_url=None,
        ),
    ]

    exported = export_books_to_csv(records)
    reader = csv.reader(io.StringIO(exported))
    header = next(reader)
    assert tuple(header) == EXPORT_CSV_HEADERS
    first_exported = next(reader)
    assert first_exported[header.index("ISBN13")] == "9780441172719"
    assert not first_exported[header.index("ISBN13")].startswith("=")
    assert first_exported[header.index("Read Count")] == "3"
    assert first_exported[header.index("Leafline Rating 10")] == "9"
    assert first_exported[header.index("Leafline Duration Minutes")] == "1260"

    _ = next(reader)
    third_exported = next(reader)
    assert third_exported[header.index("ISBN")] == "0441172717"
    assert third_exported[header.index("ISBN13")] == "9780441172719"
    assert third_exported[header.index("Leafline Rating 10")] == ""

    reparsed = parse_books_csv(exported)
    assert reparsed.detected_format == "leafline"
    assert reparsed.total_rows == 3
    assert reparsed.invalid_rows == ()

    r1, r2, r3 = reparsed.rows
    assert r1.title == "Dune"
    assert r1.authors == ("Frank Herbert", "Jane Doe")
    assert r1.isbn == "9780441172719"
    assert r1.status == "completed"
    assert r1.rating == 9
    assert r1.rereads == 2
    assert r1.notes == "First line\nSecond line"
    assert r1.read_date == "2024-05-12"
    assert r1.publish_date == "1965-08"
    assert r1.book_format == "audiobook"
    assert r1.page_count == 688
    assert r1.duration_minutes == 1260
    assert r1.language == "en"
    assert r1.literary_form == "novel"
    assert r1.genres == ("Fiction", "Science Fiction")
    assert r1.cover_url == "https://covers.example.com/dune.jpg"

    assert r2.isbn is None
    assert r2.status == "abandoned"
    assert r2.rating == 0
    assert r2.rereads == 0
    assert r2.language == "es"
    assert r2.literary_form == "essay"
    assert r2.genres == ("Non-Fiction",)

    assert r3.isbn == "9780441172719"
    assert r3.status == "to_read"
    assert r3.rating is None
    assert r3.rereads == 0


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("=SUM(A1:A2)", "'=SUM(A1:A2)"),
        ("+1234", "'+1234"),
        ("-cmd", "'-cmd"),
        ("@mention", "'@mention"),
        ("\tindented", "'\tindented"),
        ("\rcarriage", "'\rcarriage"),
        ("Normal Title", "Normal Title"),
        ("9780441172719", "9780441172719"),
        ("", ""),
    ],
)
def test_sanitize_csv_cell(raw: str, expected: str) -> None:
    assert sanitize_csv_cell(raw) == expected


def test_export_escapes_formula_injection_cells() -> None:
    record = _make_user_book(
        title="=HYPERLINK('https://evil.example')",
        authors=["+Jane Doe"],
        notes="@review payload",
        publisher="-Evil Press",
    )
    exported = export_books_to_csv([record])
    reader = csv.DictReader(io.StringIO(exported))
    row = next(reader)
    assert row["Title"].startswith("'")
    assert row["Author"].startswith("'")
    assert row["My Review"].startswith("'")
    assert row["Publisher"].startswith("'")
    assert row["ISBN13"] == "9780441172719"


def test_duplicate_lookup_prefers_isbn_then_match_key() -> None:
    existing_isbn = _make_user_book(
        10, isbn="9780441172719", title="Dune", authors=["Frank Herbert"]
    )
    existing_no_isbn = _make_user_book(
        11, isbn=None, title="The Left Hand of Darkness", authors=["Ursula K. Le Guin"]
    )
    by_isbn, by_match_key = build_existing_lookup([existing_isbn, existing_no_isbn])

    csv_text = (
        "Title,Author,ISBN13,Exclusive Shelf\n"
        "Dune (Deluxe Edition),Another Name,9780441172719,read\n"
        "Left Hand of Darkness: Anniversary Edition,Ursula K. Le Guin,,read\n"
        "Brand New Book,Alex Reader,,to-read\n"
    )
    parsed = parse_books_csv(csv_text)

    assert match_existing_record(parsed.rows[0], by_isbn, by_match_key) is existing_isbn
    assert match_existing_record(parsed.rows[1], by_isbn, by_match_key) is existing_no_isbn
    assert match_existing_record(parsed.rows[2], by_isbn, by_match_key) is None


def test_parse_rejects_empty_missing_title_oversize_and_too_many_rows() -> None:
    with pytest.raises(ValueError, match="empty"):
        parse_books_csv("   \n  ")

    with pytest.raises(ValueError, match="Title"):
        parse_books_csv("Author,Rating\nAlex Reader,5\n")

    oversize = "Title\n" + ("x" * (MAX_CSV_BYTES + 1))
    with pytest.raises(ValueError, match="maximum size"):
        parse_books_csv(oversize)

    too_many = "Title\n" + "\n".join(f"Book {i}" for i in range(MAX_CSV_ROWS + 1))
    with pytest.raises(ValueError, match="maximum row limit"):
        parse_books_csv(too_many)


def test_multi_edition_same_work_and_authorless_isbnless_matching() -> None:
    dune_ed1 = _make_user_book(1, isbn="9780441172719", title="Dune", authors=["Frank Herbert"])
    authorless_existing = _make_user_book(2, isbn=None, title="Untitled Zine", authors=[])
    cloud_isbnless = _make_user_book(3, isbn=None, title="The Hobbit", authors=["J.R.R. Tolkien"])
    by_isbn, by_match_key = build_existing_lookup([dune_ed1, authorless_existing, cloud_isbnless])

    csv_text = (
        "Title,Author,ISBN13,Exclusive Shelf\n"
        # Different ISBN edition of Dune must NOT collide with dune_ed1
        'Dune,Frank Herbert,"=""9780441013593""",read\n'
        # ISBN-less row for Dune still matches existing dune_ed1
        "Dune,Frank Herbert,,read\n"
        # Authorless ISBN-less row matches existing authorless_existing
        "Untitled Zine,,,to-read\n"
        # ISBN row matches existing ISBN-less Cloud Mode record
        'The Hobbit,J.R.R. Tolkien,"=""9780044403371""",read\n'
    )
    parsed = parse_books_csv(csv_text)

    assert match_existing_record(parsed.rows[0], by_isbn, by_match_key) is None
    assert match_existing_record(parsed.rows[1], by_isbn, by_match_key) is dune_ed1
    assert match_existing_record(parsed.rows[2], by_isbn, by_match_key) is authorless_existing
    assert match_existing_record(parsed.rows[3], by_isbn, by_match_key) is cloud_isbnless


def test_csv_security_redos_null_bytes_field_caps_open_date_and_formula_spaces() -> None:
    # Linear-time HTML tag stripping (ReDoS regression guard)
    start = time.monotonic()
    cleaned = _clean_notes("<a" + (" " * 16_000), [])
    elapsed = time.monotonic() - start
    assert elapsed < 0.5
    assert cleaned is not None

    # Leading-space / newline formula injection hardening
    assert sanitize_csv_cell(" =1+1") == "' =1+1"
    assert sanitize_csv_cell("\n+cmd") == "'\n+cmd"
    assert sanitize_csv_cell("   -2+3") == "'   -2+3"
    assert sanitize_csv_cell("  @SUM(A1)") == "'  @SUM(A1)"

    # Null bytes, oversized title/publisher/authors, and open-ended StoryGraph date range
    long_authors = "; ".join(
        [
            f"Author {i} " + ("x" * (MAX_AUTHOR_NAME_LENGTH + 20))
            for i in range(MAX_AUTHORS_COUNT + 5)
        ]
    )
    long_publisher = "P" * (MAX_PUBLISHER_LENGTH + 50)
    too_long_title = "T" * (MAX_TITLE_LENGTH + 1)
    csv_text = (
        "Title,Authors,Read Status,Dates Read,Publisher,Review\n"
        f'"Clean\x00 Title","{long_authors}",currently-reading,'
        f'2024/01/01-,"{long_publisher}","Note\x00text"\n'
        f'"{too_long_title}",Jane Doe,read,,,\n'
    )
    parsed = parse_books_csv(csv_text)
    assert len(parsed.invalid_rows) == 1
    assert "exceeds 500 characters" in parsed.invalid_rows[0].reason

    row = parsed.rows[0]
    assert "\x00" not in row.title
    assert row.notes is not None and "\x00" not in row.notes
    assert row.read_date is None  # open-ended "2024/01/01-" is not a finish date
    assert len(row.authors) <= MAX_AUTHORS_COUNT
    assert all(len(a) <= MAX_AUTHOR_NAME_LENGTH for a in row.authors)
    assert row.publisher is not None and len(row.publisher) <= MAX_PUBLISHER_LENGTH
