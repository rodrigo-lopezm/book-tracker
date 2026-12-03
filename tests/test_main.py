from collections.abc import Iterator
from typing import NoReturn

import pytest

import main as cli
from src.core.interfaces import BookProvider
from src.core.models import Book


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
        publish_date="1937",
    )

    assert cli.format_book(book) == (
        "Title: The Hobbit\nAuthor(s): J. R. R. Tolkien, Another Author\nPublish date: 1937"
    )


def test_format_book_uses_unknown_for_missing_details() -> None:
    book = Book(
        isbn="9780044403371",
        title="",
        authors=[None, ""],
        publish_date=None,
    )

    assert cli.format_book(book) == "Title: Unknown\nAuthor(s): Unknown\nPublish date: Unknown"


def test_run_cli_continues_after_invalid_and_not_found(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    book = Book(
        isbn="0441172717",
        title="Dune",
        authors=["Frank Herbert"],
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
    assert "Goodbye." in output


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
