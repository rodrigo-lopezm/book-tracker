# Requirements

### Overview & Goals
You asked for guidance, not code, on building Milestone 2 from `context.md`: a simple interactive terminal loop in `main.py`. The user types an ISBN and sees the book's title, authors, and publish date. This plan is a walkthrough you implement yourself, one small step at a time, following the pacing and simplicity rules in `context.md`.

### Scope
**In scope**
- A minimal input loop in `main.py`.
- Local ISBN validation before any network call.
- Looking up the book through `OpenLibraryClient` and printing title, authors, and publish date.
- Friendly handling of invalid input, not-found books, a missing `USER_AGENT`, and exit.
- One small test for any pure formatting helper you add.

**Out of scope**
- SQLite persistence (Milestone 3).
- Menus, argparse subcommands, rich/colour libraries, async code, mocks of the network.
- Reading status, ratings, and notes (Milestone 4).

### Functional Requirements
- The program prompts for an ISBN repeatedly until the user quits (for example by typing `q` or an empty line).
- Hyphens and spaces in the input are tolerated.
- An invalid ISBN prints a short message and the loop continues.
- A valid ISBN that is not found prints a "not found" message and the loop continues.
- A found book prints its title, authors, and publish date. Missing values display a sensible fallback.
- The program never crashes with a traceback on normal user mistakes, and Ctrl+C or Ctrl+D exits cleanly.
- The `USER_AGENT` error from `OpenLibraryClient()` is reported in plain words, and the program exits.

# Technical Design

### Current Implementation
- `main.py` is an empty stub containing only `if __name__ == '__main__': pass`.
- `src/infrastructure/open_library.py`:
  - `OpenLibraryClient()` raises `ValueError` if `USER_AGENT` is not configured.
  - `get_by_isbn(isbn) -> Optional[Book]` validates the ISBN and returns `None` on invalid input, a 404, or a network error. It logs these at warning/error level.
  - The module has its own `main()` that sets up DEBUG logging. That is a demo and should not be copied into the CLI.
- `src/core/utils.py` has `validate_isbn(str) -> bool` and `clean_isbn(str) -> str`.
- `src/core/models.py` has the `Book` dataclass with `isbn`, `title`, `authors: List[str]`, `publish_date: Optional[str]` and other optional fields.
- Imports use the `src.` package prefix, so run from the project root.

### Key Decisions
- **Plain `input()` loop**, with no CLI framework. This matches the "simplicity first" rule in `context.md`.
- **Validate in the CLI first** with `utils.validate_isbn`, so you can tell the user why the input was rejected. The client's own validation stays as a safety net.
- **Keep `main.py` thin.** It only handles user interaction. Lookup logic stays in the provider.
- **Depend on the `BookProvider` interface where practical.** Create the concrete `OpenLibraryClient` once at startup and pass it into the loop function. This makes later swapping or testing easy without extra frameworks.
- **Logging stays quiet by default.** Use WARNING level or higher so log lines don't clutter the prompt.

### Guided Steps (what to build, no code)
1. **Skeleton:** in `main.py`, define a `main()` function and call it from the `if __name__ == '__main__'` guard. Print a short welcome and how to quit.
2. **Startup:** create the `OpenLibraryClient` once, before the loop. Wrap it in `try/except ValueError`. On failure, print a hint to set `USER_AGENT` in `.env` (see `.env.example`) and exit.
3. **Loop:** use `while True` with `input("ISBN (q to quit): ")`. Strip the answer and, if it is a quit word or empty, break out.
4. **Validate:** pass the input to `validate_isbn`. If it is false, print a short explanation (10 or 13 characters, correct checksum) and `continue`.
5. **Lookup:** call `get_by_isbn`. If the result is `None`, print "not found or lookup failed" and `continue`.
6. **Display:** write a small separate function that takes a `Book` and returns the text to show: title, authors joined by commas, publish date. Use fallbacks such as "Unknown" for empty authors or a missing date. Keeping it separate from `print` makes it easy to test.
7. **Robust exit:** catch `KeyboardInterrupt` and `EOFError` around the loop so Ctrl+C and Ctrl+D end the program with a goodbye message.
8. **Logging:** call `logging.basicConfig(level=logging.WARNING)` once in `main()`. Decide whether you want the client's error logs visible. If they are noisy, raise the level to CRITICAL for the CLI, or keep your own messages as the main feedback.
9. **Test (optional, small):** add a test for the display-formatting function in `tests`. It needs no network, which fits the "core logic first, mocks deferred" policy. Note that the existing file is `tests/test_.py`, while `context.md` mentions `test_utils.py`.
10. **Manual check:** run `uv run  python main.py` from the project root and try a valid ISBN-13 such as `9780044403371` (the one used in the client's demo), the same ISBN with hyphens, an invalid checksum, a random valid-looking ISBN that doesn't exist, an empty line, `q`, and Ctrl+C.
11. **Update `context.md`:** tick the "CLI Interaction" checkbox when it works.

### Risks
- Running `python src/...` directly breaks the `src.` imports. Always run from the project root.
- Missing `.env` or `USER_AGENT` stops startup. This is intended, so make the message clear.
- The client returns `None` for several different failures, so the CLI can't tell "not found" from "network down". Use a combined message for now. Distinguishing them can wait for a later step.

# Testing

### Validation Approach
Manual runs of `uv run  python main.py` from the project root, plus one pure unit test for the formatting function.

### Key Scenarios
- A valid ISBN prints title, authors, and publish date.
- Hyphenated or space-separated input works.
- `q` or an empty line exits cleanly.

### Edge Cases
- An invalid checksum or wrong length shows a message and the loop continues.
- A valid but unknown ISBN shows "not found".
- A book with no authors or no publish date shows fallbacks.
- Ctrl+C and Ctrl+D exit without a traceback.
- A missing `USER_AGENT` shows a helpful message and exits.

### Test Changes
- Add a small test for the display function. Skip network mocks, as `context.md` defers them.

# Delivery Steps

### ✓ Step 1: Build the interactive input loop skeleton in main.py
Running `uv run  python main.py` shows a prompt, accepts input repeatedly, and quits on `q`, an empty line, Ctrl+C or Ctrl+D.

- Define `main()` in `main.py` and call it from the `__main__` guard.
- Print a welcome message with quit instructions.
- Add a `while True` loop around `input()`, stripping the answer.
- Handle `KeyboardInterrupt` and `EOFError` with a goodbye message.
- Set logging to WARNING so the prompt stays clean.

###   Step 2: Wire ISBN validation and the Open Library lookup into the loop
Entering an ISBN triggers validation, then a lookup, with a clear message for each failure path.

- Create `OpenLibraryClient` once at startup, inside `try/except ValueError`, with a hint about `USER_AGENT` in `.env`.
- Validate each input with `utils.validate_isbn` and explain rejections.
- Call `get_by_isbn` and report "not found or lookup failed" when it returns `None`.
- Continue the loop after every failure.

###   Step 3: Display book details and verify manually
A found book prints title, authors, and publish date, and the whole flow is checked by hand and with one small test.

- Write a separate function that turns a `Book` into display text, with fallbacks for missing authors or date.
- Add one pure test for that function in `tests`.
- Run through the manual scenarios: valid ISBN, hyphenated ISBN, bad checksum, unknown ISBN, empty input, `q`, Ctrl+C.
- Tick the "CLI Interaction" item in `context.md`.