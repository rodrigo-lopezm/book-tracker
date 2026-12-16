from collections.abc import Iterator
from typing import NoReturn

import pytest

import main as cli
from src.core.errors import ProviderUnavailableError
from src.core.interfaces import BookProvider
from src.core.models import Book, UserBook
from src.infrastructure.database import CachedBookProvider, SQLiteBookRepository


class StubProvider(BookProvider):
    def __init__(self, results: list[Book | None]) -> None:
        self.results: Iterator[Book | None] = iter(results)
        self.requested_isbns: list[str] = []

    def get_by_isbn(self, isbn: str) -> Book | None:
        self.requested_isbns.append(isbn)
        return next(self.results)


def captured_text(capsys: pytest.CaptureFixture[str]) -> str:
    return capsys.readouterr().out


def test_format_book_displays_book_details() -> None:
    book = Book(
        isbn="9780044403371",
        title="The Hobbit",
        authors=["J. R. R. Tolkien", "Another Author"],
        genres=["Classics", "Fantasy"],
        publish_date="1937",
    )

    assert cli.format_book(book) == (
        "Title: The Hobbit\n"
        "Author(s): J. R. R. Tolkien, Another Author\n"
        "Publish date: 1937\n"
        "Genre(s): Classics, Fantasy"
    )


def test_format_book_includes_optional_edition_details() -> None:
    book = Book(
        isbn="9780451524935",
        title="1984",
        authors=["George Orwell"],
        genres=["Classics", "Science Fiction"],
        publish_date="1949",
        literary_form="novel",
        format="paperback",
        language="en",
        publisher="Signet Classics",
    )

    assert cli.format_book(book) == (
        "Title: 1984\n"
        "Author(s): George Orwell\n"
        "Publish date: 1949\n"
        "Genre(s): Classics, Science Fiction\n"
        "Literary form: novel\n"
        "Format: paperback\n"
        "Language: en\n"
        "Publisher: Signet Classics"
    )


def test_format_book_uses_unknown_for_missing_details() -> None:
    book = Book(
        isbn="9780044403371",
        title="",
        authors=[None, ""],
        genres=None,
        publish_date=None,
    )

    assert cli.format_book(book) == (
        "Title: Unknown\nAuthor(s): Unknown\nPublish date: Unknown\nGenre(s): Unknown"
    )


def test_format_user_book_displays_personal_reading_fields() -> None:
    record = UserBook(
        id=1,
        user_id="local",
        book=Book(
            isbn="9780441172719",
            title="Dune",
            authors=["Frank Herbert"],
            genres=["Science Fiction"],
            publish_date="1965-08-01",
        ),
        status="completed",
        rating=10,
        rereads=1,
        notes="Masterpiece",
        read_date="2025-08-01",
    )

    assert cli.format_user_book(record) == (
        "Title: Dune\n"
        "Author(s): Frank Herbert\n"
        "Publish date: 1965-08-01\n"
        "Genre(s): Science Fiction\n"
        "Status: completed | Rating: 5/5 | Rereads: 1 | Read date: 2025-08-01\n"
        "Notes: Masterpiece"
    )


def test_format_rating_handles_half_stars_zero_and_unrated() -> None:
    assert cli.format_rating(None) == "Unrated"
    assert cli.format_rating(0) == "0/5"
    assert cli.format_rating(1) == "0.5/5"
    assert cli.format_rating(5) == "2.5/5"
    assert cli.format_rating(8) == "4/5"
    assert cli.format_rating(9) == "4.5/5"
    assert cli.format_rating(10) == "5/5"


def test_prompt_manual_book_normalizes_full_user_input(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = iter(
        [
            "y",
            "  Dune  ",
            "Herbert, Frank; Le Guin, Ursula K.",
            "August 1, 1965",
            "Fiction / Science Fiction, Grim",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(responses))

    book = cli.prompt_manual_book("044-117 271-7")

    assert book == Book(
        isbn="9780441172719",
        title="Dune",
        authors=["Frank Herbert", "Ursula K. Le Guin"],
        genres=["Horror & Dark", "Science Fiction"],
        publish_date="1965-08-01",
    )


@pytest.mark.parametrize("confirm", ["", "n", "N", "no"])
def test_prompt_manual_book_returns_none_when_declined(
    confirm: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("builtins.input", lambda _prompt="": confirm)

    assert cli.prompt_manual_book("9780044403371") is None


def test_prompt_manual_book_cancels_on_blank_title(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    responses = iter(["yes", "   "])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(responses))

    assert cli.prompt_manual_book("9780044403371") is None
    assert "Manual entry canceled." in captured_text(capsys)


def test_prompt_user_book_validates_and_keeps_defaults(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    responses = iter(["y", "completed", "5", "1", "2025-08-01", "Great read"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(responses))

    result = cli.prompt_user_book()

    assert result == cli.ReadingRecordInput(
        status="completed",
        rating=5,
        rereads=1,
        notes="Great read",
        read_date="2025-08-01",
    )

    invalid_responses = iter(["y", "finished", "", "", "", ""])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(invalid_responses))

    assert cli.prompt_user_book() is None
    assert "Invalid reading record:" in captured_text(capsys)


def test_run_cli_continues_after_invalid_choice_and_invalid_or_missing_isbn(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    book = Book(
        isbn="0441172717",
        title="Dune",
        authors=["Frank Herbert"],
        genres=["Science Fiction"],
        publish_date="1965",
    )
    provider = StubProvider([None, book])
    responses = iter(["9", "1", "not an ISBN", "1", "978-0-04-440337-1", "1", "0441172717", "q"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(responses))

    cli.run_cli(provider)

    output = captured_text(capsys)
    assert provider.requested_isbns == ["978-0-04-440337-1", "0441172717"]
    assert "Invalid choice." in output
    assert "Invalid ISBN" in output
    assert "Book not found in local catalog or external providers." in output
    assert "Title: Dune" in output
    assert "Genre(s): Science Fiction" in output
    assert "Goodbye." in output


def test_run_cli_saves_manual_entry_tracks_updates_lists_and_searches(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = StubProvider([None])
    responses = iter(
        [
            "2",  # empty library
            "1",  # lookup + manual entry + track
            "044-117 271-7",
            "y",
            "Dune",
            "Herbert, Frank",
            "August 1, 1965",
            "Science Fiction",
            "y",
            "reading",
            "",
            "",
            "",
            "Started today",
            "1",  # cached lookup + update existing record
            "9780441172719",
            "y",
            "completed",
            "9",
            "1",
            "2025-09-10",
            "Finished and loved it",
            "2",  # list library
            "3",  # FTS5 title search
            "Dune",
            "q",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(responses))

    with SQLiteBookRepository(":memory:") as repository:
        provider = CachedBookProvider(source, repository)
        cli.run_cli(provider, repository=repository)
        stored_record = repository.get_user_book_by_isbn("local", "0441172717")

    output = captured_text(capsys)
    assert source.requested_isbns == ["0441172717"]
    assert stored_record == UserBook(
        id=1,
        user_id="local",
        book=Book(
            isbn="9780441172719",
            title="Dune",
            authors=["Frank Herbert"],
            genres=["Science Fiction"],
            publish_date="1965-08-01",
        ),
        status="completed",
        rating=9,
        rereads=1,
        notes="Finished and loved it",
        read_date="2025-09-10",
    )
    assert "Your library is empty." in output
    assert "Reading record saved." in output
    assert "Status: completed | Rating: 4.5/5 | Rereads: 1 | Read date: 2025-09-10" in output
    assert "Notes: Finished and loved it" in output


def test_run_cli_search_reports_no_matches(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    provider = StubProvider([])
    responses = iter(["3", "Nonexistent", "q"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(responses))

    with SQLiteBookRepository(":memory:") as repository:
        cli.run_cli(provider, repository=repository)

    assert "No matching books found." in captured_text(capsys)


@pytest.mark.parametrize("exit_error", [KeyboardInterrupt, EOFError])
def test_run_cli_handles_terminal_exit_during_manual_entry(
    exit_error: type[KeyboardInterrupt] | type[EOFError],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    provider = StubProvider([None])
    step = 0

    def interrupting_input(_prompt: str = "") -> str:
        nonlocal step
        step += 1
        if step == 1:
            return "1"
        if step == 2:
            return "9780044403371"
        if step == 3:
            return "y"
        raise exit_error

    monkeypatch.setattr("builtins.input", interrupting_input)

    with SQLiteBookRepository(":memory:") as repository:
        cli.run_cli(provider, repository=repository)
        assert repository.get_book_by_isbn("9780044403371") is None

    assert "Goodbye." in captured_text(capsys)


@pytest.mark.parametrize("response", ["", "q", "Q"])
def test_run_cli_quits_without_lookup(
    response: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    provider = StubProvider([])
    monkeypatch.setattr("builtins.input", lambda _prompt="": response)

    cli.run_cli(provider)

    assert provider.requested_isbns == []
    assert "Goodbye." in captured_text(capsys)


@pytest.mark.parametrize("exit_error", [KeyboardInterrupt, EOFError])
def test_run_cli_handles_terminal_exit(
    exit_error: type[KeyboardInterrupt] | type[EOFError],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    provider = StubProvider([])

    def stop_input(_prompt: str = "") -> NoReturn:
        raise exit_error

    monkeypatch.setattr("builtins.input", stop_input)

    cli.run_cli(provider)

    assert provider.requested_isbns == []
    assert "Goodbye." in captured_text(capsys)


def test_main_reports_missing_user_agent(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.delenv("USER_AGENT", raising=False)

    cli.main()

    assert "USER_AGENT in .env" in captured_text(capsys)


def test_main_wires_fallback_chain_and_closes_resources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    class FakeOpenLibrary(BookProvider):
        def __enter__(self) -> "FakeOpenLibrary":
            events.append("ol_enter")
            return self

        def __exit__(self, *_args: object) -> None:
            events.append("ol_exit")

        def get_by_isbn(self, isbn: str) -> Book | None:
            events.append(f"ol:{isbn}")
            return None

    class FakeGoogleBooks(BookProvider):
        def __enter__(self) -> "FakeGoogleBooks":
            events.append("gb_enter")
            return self

        def __exit__(self, *_args: object) -> None:
            events.append("gb_exit")

        def get_by_isbn(self, isbn: str) -> Book | None:
            events.append(f"gb:{isbn}")
            return Book(isbn="9780441172719", title="Dune", authors=["Frank Herbert"])

    captured: dict[str, object] = {}

    def fake_run_cli(
        provider: BookProvider,
        repository: SQLiteBookRepository | None = None,
    ) -> None:
        captured["provider"] = provider
        captured["repository"] = repository
        captured["result"] = provider.get_by_isbn("0441172717")

    monkeypatch.setattr(cli, "OpenLibraryClient", FakeOpenLibrary)
    monkeypatch.setattr(cli, "GoogleBooksClient", FakeGoogleBooks)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setattr(cli, "run_cli", fake_run_cli)

    cli.main()

    assert isinstance(captured["provider"], CachedBookProvider)
    assert isinstance(captured["repository"], SQLiteBookRepository)
    assert captured["result"] == Book(
        isbn="9780441172719",
        title="Dune",
        authors=["Frank Herbert"],
    )
    assert events == [
        "ol_enter",
        "gb_enter",
        "ol:0441172717",
        "gb:0441172717",
        "gb_exit",
        "ol_exit",
    ]


def test_main_reports_invalid_database_url(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    created_clients: list[object] = []

    class DummyOpenLibrary:
        def __init__(self) -> None:
            self.closed = False
            created_clients.append(self)

        def close(self) -> None:
            self.closed = True

    monkeypatch.setattr(cli, "OpenLibraryClient", DummyOpenLibrary)
    monkeypatch.setenv("DATABASE_URL", "mysql://invalid/db")

    cli.main()

    assert len(created_clients) == 1
    assert getattr(created_clients[0], "closed", False) is True
    assert "Database configuration error" in captured_text(capsys)


def test_prompt_user_book_clears_optional_fields_with_dash(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    existing = cli.UserBook(
        id=1,
        user_id="local",
        book=Book(isbn="9780441172719", title="Dune", authors=["Frank Herbert"]),
        status="completed",
        rating=5,
        rereads=2,
        notes="Great book",
        read_date="2025-08-01",
    )
    inputs = iter(["y", "", "-", "", "-", "-"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs))

    result = cli.prompt_user_book(existing)
    assert result is not None
    assert result.status == "completed"
    assert result.rating is None
    assert result.rereads == 2
    assert result.read_date is None
    assert result.notes is None


def test_run_cli_reports_unavailable_library_when_repository_is_none(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    provider = StubProvider([])
    inputs = iter(["2", "3", "q"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs))

    cli.run_cli(provider, repository=None)

    output = captured_text(capsys)
    assert output.count("Local library is unavailable.") == 2
    assert "Goodbye." in output


def test_prompt_user_book_returns_none_when_declined(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("builtins.input", lambda _prompt="": "n")
    assert cli.prompt_user_book() is None


def test_run_cli_handles_declined_manual_entry_and_declined_tracking(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    found_book = Book(isbn="9780441172719", title="Dune", authors=["Frank Herbert"])
    provider = StubProvider([None, found_book])
    inputs = iter(
        [
            "1",
            "9780441172719",
            "n",  # decline manual entry after miss
            "1",
            "9780441172719",
            "n",  # decline tracking after hit
            "q",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs))

    with SQLiteBookRepository(":memory:") as repository:
        cli.run_cli(provider, repository=repository)
        assert repository.list_user_books(cli.DEFAULT_USER_ID) == []

    output = captured_text(capsys)
    assert "Book not found in local catalog or external providers." in output
    assert "Title: Dune" in output
    assert "Reading record saved." not in output


def test_run_cli_reports_upstream_provider_outage_distinctly(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class FailingProvider(BookProvider):
        def get_by_isbn(self, isbn: str) -> Book | None:
            raise ProviderUnavailableError("Open Library returned HTTP 503.")

    inputs = iter(["1", "9780441172719", "n", "q"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs))

    with SQLiteBookRepository(":memory:") as repository:
        cli.run_cli(FailingProvider(), repository=repository)

    output = captured_text(capsys)
    assert "External catalog lookup failed: Open Library returned HTTP 503." in output
