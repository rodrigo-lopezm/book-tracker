from collections.abc import Iterator
from typing import NoReturn

import pytest

import main as cli
from src.core.interfaces import BookProvider
from src.core.models import Book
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


def test_run_cli_continues_after_invalid_and_not_found(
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
    responses = iter(["not an ISBN", "978-0-04-440337-1", "0441172717", "q"])

    def next_input(_prompt: str = "") -> str:
        return next(responses)

    monkeypatch.setattr("builtins.input", next_input)

    cli.run_cli(provider)

    output = captured_text(capsys)
    assert provider.requested_isbns == ["978-0-04-440337-1", "0441172717"]
    assert "Invalid ISBN" in output
    assert "Book not found or lookup failed." in output
    assert "Title: Dune" in output
    assert "Genre(s): Science Fiction" in output
    assert "Goodbye." in output


def test_run_cli_saves_manual_entry_and_serves_subsequent_lookup_from_cache(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    source = StubProvider([None])
    responses = iter(
        [
            "044-117 271-7",
            "y",
            "Dune",
            "Herbert, Frank",
            "August 1, 1965",
            "Science Fiction",
            "9780441172719",
            "q",
        ]
    )
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(responses))

    with SQLiteBookRepository(":memory:") as repository:
        provider = CachedBookProvider(source, repository)
        cli.run_cli(provider, save_book=repository.save_book)
        stored = repository.get_book_by_isbn("0441172717")

    output = captured_text(capsys)
    assert source.requested_isbns == ["0441172717"]
    assert stored == Book(
        isbn="9780441172719",
        title="Dune",
        authors=["Frank Herbert"],
        genres=["Science Fiction"],
        publish_date="1965-08-01",
    )
    assert output.count("Title: Dune") == 2
    assert "Genre(s): Science Fiction" in output


def test_run_cli_skips_saving_when_manual_entry_declined(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = StubProvider([None])
    saved: list[Book] = []
    responses = iter(["9780044403371", "n", "q"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(responses))

    cli.run_cli(provider, save_book=saved.append)

    assert saved == []


@pytest.mark.parametrize("exit_error", [KeyboardInterrupt, EOFError])
def test_run_cli_handles_terminal_exit_during_manual_entry(
    exit_error: type[KeyboardInterrupt] | type[EOFError],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    provider = StubProvider([None])
    saved: list[Book] = []
    step = 0

    def interrupting_input(_prompt: str = "") -> str:
        nonlocal step
        step += 1
        if step == 1:
            return "9780044403371"
        if step == 2:
            return "y"
        raise exit_error

    monkeypatch.setattr("builtins.input", interrupting_input)

    cli.run_cli(provider, save_book=saved.append)

    assert saved == []
    assert "Goodbye." in captured_text(capsys)


@pytest.mark.parametrize("response", ["", "q", "Q"])
def test_run_cli_quits_without_lookup(
    response: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    provider = StubProvider([])

    def fixed_input(_prompt: str = "") -> str:
        return response

    monkeypatch.setattr("builtins.input", fixed_input)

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

    def fake_run_cli(provider: BookProvider, save_book: object = None) -> None:
        captured["provider"] = provider
        captured["save_book"] = save_book
        captured["result"] = provider.get_by_isbn("0441172717")

    monkeypatch.setattr(cli, "OpenLibraryClient", FakeOpenLibrary)
    monkeypatch.setattr(cli, "GoogleBooksClient", FakeGoogleBooks)
    monkeypatch.setattr(cli, "SQLiteBookRepository", lambda: SQLiteBookRepository(":memory:"))
    monkeypatch.setattr(cli, "run_cli", fake_run_cli)

    cli.main()

    assert isinstance(captured["provider"], CachedBookProvider)
    assert callable(captured["save_book"])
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
