# Requirements

> **Historical Milestone Design Guide:** This document captures the original design notes for Milestone 4.3. For current end-to-end architecture, schema, API contracts, and deployment instructions, see [`AGENTS.md`](../../AGENTS.md), [`README.md`](../../README.md), and [`docs/PLAN.md`](../PLAN.md).

### Overview & Goals
Milestone 4.3 wires the complete book-lookup fallback chain (`Local DB -> Open Library -> Google Books -> Manual Entry`) into `main.py` and unifies normalization across **every filterable and sortable `Book` field** (`isbn`, `title`, `authors`, `genres`, `publish_date`). After this increment, a book fetched from Open Library, Google Books, or manual entry produces consistent, comparable, sortable metadata—so filtering and sorting behave identically regardless of which provider supplied the record.

### Scope
**In scope**
- [x] Pure normalizers in `src/core/normalizers.py` for every filterable/sortable field:
  - `normalize_title` (whitespace cleanup and `"Unknown title"` fallback).
  - `normalize_publish_date` (sortable ISO-8601 prefixes: `YYYY-MM-DD`, `YYYY-MM`, or `YYYY`, else `None`).
  - Enhanced `normalize_genres` (broad cross-provider synonym collapsing such as `"grim"`/`"dark"`/`"gothic"`/`"horror"` → a single canonical category, redundant broad-parent pruning, and deterministic sorting).
  - `normalize_book(book: Book) -> Book` applying canonical ISBN-13, title, authors, genres, and publish date in one shared pipeline.
- [x] A reusable `FallbackBookProvider(BookProvider)` that queries an ordered sequence of providers and returns the first match.
- [x] Applying `normalize_book` consistently across `OpenLibraryClient`, `GoogleBooksClient`, and manual entry.
- [x] Wiring `CachedBookProvider(FallbackBookProvider([open_library, google_books]), repository)` in `main.py` with clean resource cleanup (`with`).
- [x] Interactive manual-entry prompt in `main.py` when all providers return `None`, persisting the normalized `Book` to `SQLiteBookRepository`.
- [x] Unit tests for date/genre/book normalization, fallback ordering/short-circuiting, provider parity, and CLI manual-entry flows.

**Out of scope**
- Personal reading records (`status`, `rating`, `rereads`, `notes`, `read_date`) and FTS5 title search in the CLI (Increment 4.4).
- Adding CLI frameworks (`argparse`, `typer`, `rich`) or interactive menus.
- FastAPI endpoints or database switching (Milestone 5).

### Functional Requirements
- **Strict lookup order:**
  1. **Local SQLite (`SQLiteBookRepository` via `CachedBookProvider`):** Always checked first using canonical ISBN-13. On a hit, **zero** external API requests are made.
  2. **Open Library (`OpenLibraryClient`):** Queried first on a local cache miss. On a hit, Google Books is **not** called and the result is saved to SQLite.
  3. **Google Books (`GoogleBooksClient`):** Queried only if Open Library returns `None`. On a hit, the result is saved to SQLite.
  4. **Manual Entry (CLI prompt):** Offered only when both external providers return `None`.
- **Cross-provider parity & filterable-field normalization:**
  - **`isbn`:** Canonical 13-digit ISBN via `to_isbn13`.
  - **`title`:** Collapsed internal whitespace, stripped edges, fallback to `"Unknown title"` when blank.
  - **`authors`:** Normalized via `normalize_authors` (`"Last, First"` → `"First Last"`, whitespace/punctuation cleanup, case-insensitive deduplication).
  - **`publish_date`:** Normalized into lexicographically sortable ISO-8601 strings preserving available precision (never inventing fake month/day numbers):
    - Full date (`"August 1, 1965"`, `"1 Aug 1965"`, `"1965/08/01"`, `"1965-08-01"`, `"1965-08-01T00:00:00Z"`) → `"1965-08-01"`.
    - Year + month (`"August 1965"`, `"Aug 1965"`, `"1965-08"`, `"08/1965"`) → `"1965-08"`.
    - Year-only / noisy strings (`"1954."`, `"c1965"`, `"[1979]"`, `"1965?"`, `"Published in 1965"`) → `"1965"`.
    - Empty or unparseable strings (`""`, `"Unknown"`, `"n.d."`) → `None`.
  - **`genres`:**
    - Collapse closely related provider tags into one finite canonical taxonomy—for example, `"grim"`, `"grimdark"`, `"dark"`, `"gothic"`, `"horror"`, `"macabre"` all map to one canonical genre (e.g., `"Horror & Dark"`), `"dystopian"` / `"space opera"` / `"cyberpunk"` / `"sci-fi"` → `"Science Fiction"`, `"crime"` / `"noir"` / `"mystery"` / `"thriller"` → `"Mystery & Thriller"`, `"love stories"` / `"romance"` → `"Romance"`, `"young adult"` / `"ya"` → `"Young Adult"`.
    - Prune redundant broad parents when a specific subgenre is already present (e.g., drop `"Fiction"` if `"Science Fiction"` or `"Fantasy"` matched; drop `"Non-Fiction"` if `"History & Biography"`, `"Finance & Business"`, or `"Technology"` matched) so Open Library's flat tag list (`["Fiction", "Science Fiction"]`) matches Google Books' hierarchical path (`["Fiction / Science Fiction / General"]`).
    - Return canonical genres in **deterministic sorted order** (alphabetical) so filtering, comparison, and display are identical across providers.
- **Manual entry UX (`main.py`):**
  - When a valid ISBN is not found, print a clear message and ask whether to add it manually (e.g., `Add manually? [y/N]: `).
  - If the user declines (default `N` / empty) or cancels with a blank title, do not save anything and return cleanly to the main ISBN prompt.
  - If the user enters a title (plus optional authors, publish date, and optional genres), pass the resulting `Book` through `normalize_book(...)`, save it to `SQLiteBookRepository`, and print it with `format_book()`.
  - Subsequent lookups for the same ISBN (ISBN-10 or ISBN-13) return the manually saved book directly from SQLite.
- **Graceful exit & startup:**
  - `Ctrl+C` / `Ctrl+D` during manual entry exits cleanly without a traceback.
  - Missing `USER_AGENT` still prints the `.env` hint and exits cleanly.
  - `OpenLibraryClient`, `GoogleBooksClient`, and `SQLiteBookRepository` are all closed on exit.

# Technical Design

### Current Implementation
- `src/core/interfaces.py` defines `BookProvider.get_by_isbn(isbn: str) -> Book | None`.
- `src/core/normalizers.py` currently provides `normalize_author`, `normalize_authors`, and `normalize_genres` (with 9 canonical genres + `"Other"`, preserving input order).
- `src/core/utils.py` provides `clean_isbn`, `validate_isbn`, and `to_isbn13`.
- `src/infrastructure/database.py` provides `SQLiteBookRepository` (with `save_book`, `get_book_by_isbn`, and context-manager support) and `CachedBookProvider(source, repository)`.
- `src/infrastructure/open_library.py` implements `OpenLibraryClient(BookProvider)` with context-manager support, returning raw authors, raw `subjects`, raw `publish_date`, and `clean_isbn`.
- `src/infrastructure/google_books.py` implements `GoogleBooksClient(BookProvider)` with context-manager support, optional `GOOGLE_BOOKS_API_KEY` via `X-Goog-Api-Key`, `normalize_authors`, `normalize_genres`, and `to_isbn13`, but leaves `publishedDate` raw.
- `main.py` currently wires only `CachedBookProvider(OpenLibraryClient(), repository)` into `run_cli(provider)`.

### Key Decisions
- **One shared `normalize_book(book: Book) -> Book` pipeline:** Put `normalize_title`, `normalize_publish_date`, updated `normalize_genres`, and `normalize_book` in `src/core/normalizers.py`. Calling `normalize_book(...)` in `OpenLibraryClient`, `GoogleBooksClient`, and manual entry guarantees identical output rules everywhere without repeating cleanup code.
- **ISO-8601 precision-preserving date parsing (stdlib only):** Use `datetime.strptime` + `re` (no third-party date libraries needed):
  - Try full-date formats first (`%Y-%m-%d`, `%Y/%m/%d`, `%B %d, %Y`, `%b %d, %Y`, `%d %B %Y`, `%d %b %Y`, stripping ISO timestamps like `T00:00:00Z` and ordinal suffixes like `1st`/`2nd`/`3rd`/`4th`).
  - Next try year-month formats (`%Y-%m`, `%Y/%m`, `%B %Y`, `%b %Y`, `%m/%Y`).
  - Finally fall back to extracting a plausible 4-digit year (e.g., `1000`–`2999`) from noisy strings like `"c1965"`, `"[1979]"`, `"1954."`, or `"1965?"`.
  - Validate real calendar dates (e.g., reject `"2024-02-30"` or month `13` instead of accepting invalid ISO strings).
  - Return `None` if nothing matches.
- **Synonym-collapsed, pruned, sorted genres:**
  - Expand `_GENRE_KEYWORDS` with cross-provider synonym groups (including `"Horror & Dark"` for `"grim"`, `"grimdark"`, `"dark"`, `"gothic"`, `"horror"`, `"macabre"`, plus `"Romance"`, `"Young Adult"`, `"Historical Fiction"` / `"History & Biography"`, etc.).
  - Define two small sets of specific child genres: `_SPECIFIC_FICTION_GENRES` and `_SPECIFIC_NON_FICTION_GENRES`. After collecting matched canonical genres, remove `"Fiction"` if any `_SPECIFIC_FICTION_GENRES` matched, and remove `"Non-Fiction"` if any `_SPECIFIC_NON_FICTION_GENRES` matched.
  - Return `sorted(genres)` so the list is always in deterministic alphabetical order regardless of which API returned the tags.
  - Note: a single compound BISAC tag like `"Fiction / Dark Fantasy / Grimdark"` can either match one highest-priority genre or match all applicable specific genres (e.g., `["Fantasy", "Horror & Dark"]`). Decide which rule you prefer and document it clearly in tests—matching multiple distinct non-parent genres per tag or matching the most specific segment both work cleanly as long as it's consistent.
- **Compose, don't duplicate caching:** Keep `CachedBookProvider` on the outside and pass `FallbackBookProvider([open_library, google_books])` as its `source`.
- **Where to place `FallbackBookProvider`:** Put it in `src/core/providers.py` (pure Python—only depends on `BookProvider`, `Book`, and `validate_isbn`).
- **Keep `main.py` thin and testable:** Extract `prompt_manual_book(isbn: str) -> Book | None` and pass an optional `save_book: Callable[[Book], object] | None = None` (or `repository: SQLiteBookRepository | None = None`) into `run_cli` so existing `run_cli(provider)` tests stay clean.
- **Author delimiter for manual entry:** Use `;` to separate multiple authors (`"Herbert, Frank; Le Guin, Ursula K."`) so commas inside `"Last, First"` are preserved.

### Guided Steps (what to build, no code)
1. **Confirm your branch:** You are on `feat/fallback-chain` (with your `.env.example` comment tweak ready to include).
2. **Extend `src/core/normalizers.py` for full filterable-field parity:**
   - Add `normalize_title(raw: str | None) -> str` (collapse whitespace; return `"Unknown title"` if missing/blank).
   - Add `normalize_publish_date(raw: str | None) -> str | None` following the ISO-8601 full-date → year-month → 4-digit year → `None` cascade using `datetime.strptime` and `re`.
   - Upgrade `normalize_genres`:
     - Add cross-provider synonym groups (e.g., `"grim"`/`"grimdark"`/`"dark"`/`"gothic"`/`"horror"` → `"Horror & Dark"`, plus common synonyms for Sci-Fi, Mystery & Thriller, Romance, Young Adult, Non-Fiction).
     - Prune generic `"Fiction"` / `"Non-Fiction"` when a more specific subgenre is present.
     - Return `sorted(genres)` for deterministic ordering.
   - Add `normalize_book(book: Book) -> Book` combining `to_isbn13` (if valid), `normalize_title`, `normalize_authors`, `normalize_genres`, and `normalize_publish_date`.
3. **Build `FallbackBookProvider` (`src/core/providers.py`):**
   - Implement `FallbackBookProvider(BookProvider)` storing `tuple(providers)`.
   - Validate `isbn` locally via `validate_isbn(isbn)` before calling any provider.
   - Return the first non-`None` `Book`, or `None` if all miss.
4. **Apply `normalize_book` in both API clients:**
   - Update `src/infrastructure/open_library.py` and `src/infrastructure/google_books.py` to return `normalize_book(...)` so Open Library and Google Books produce matching `Book` shapes for the same ISBN.
   - Update affected assertions in `tests/test_open_library.py` and `tests/test_google_books.py` (see Risks below).
5. **Add manual-entry helper and wire the chain in `main.py`:**
   - Write `prompt_manual_book(isbn: str) -> Book | None` asking `"Add manually? [y/N]: "`, then Title (required—blank cancels), Authors (split on `;`), Publish date (optional—normalized via `normalize_publish_date`), and Genres (optional—split on `;` or `,`). Return `normalize_book(Book(...))`.
   - Update `run_cli` so on a total miss (`provider.get_by_isbn` returns `None`), it offers manual entry when a saver/repository is provided, saves the `Book`, and prints `format_book(book)`.
   - In `main()`, open `OpenLibraryClient`, `GoogleBooksClient`, and `SQLiteBookRepository` via `with open_library, google_books, SQLiteBookRepository() as repository:` and wire `CachedBookProvider(FallbackBookProvider([open_library, google_books]), repository)`.
6. **Write unit tests:**
   - Expand `tests/test_normalizers.py` for `normalize_title`, `normalize_publish_date`, synonym-collapsed/pruned/sorted `normalize_genres`, and `normalize_book`.
   - Create `tests/test_providers.py` testing `FallbackBookProvider` and `CachedBookProvider(FallbackBookProvider(...), repository)` with in-memory SQLite.
   - Update `tests/test_open_library.py` and `tests/test_google_books.py` (including a parity test comparing an Open Library payload and a Google Books payload for the same book).
   - Expand `tests/test_main.py` for manual entry accepted, declined, blank-title cancel, and `Ctrl+C`/`EOFError` mid-prompt.
7. **Update `agent_check.py` & `docs/PLAN.md`:**
   - Add `src/core/providers.py` to `required` files and the Import Check in `skills/verify-and-build/scripts/agent_check.py`.
   - Run `uv run python skills/verify-and-build/scripts/agent_check.py` until all checks pass.
   - Mark Increment `4.3` complete (`[x]`) in `docs/PLAN.md` and tick the checkboxes in this guide.

### Risks
- **Existing tests expecting input-order genres or raw Open Library values:**
  - `tests/test_normalizers.py` currently asserts input order (e.g., `["Fantasy", "Mystery & Thriller", "Classics"]` and `["History & Biography", "Technology", "Fiction"]`). Sorting canonical genres alphabetically changes those expected lists to `["Classics", "Fantasy", "Mystery & Thriller"]` and `["Fiction", "History & Biography", "Technology"]`—update those tests intentionally.
  - `tests/test_open_library.py` has `test_get_by_isbn_success_full_data` expecting `["Fantasy", "Adventure"]` and `test_get_by_isbn_success_isbn10` expecting `book.isbn == VALID_ISBN10`. Update them if `normalize_book` canonicalizes `OpenLibraryClient` genres and ISBN-13.
- **Ambiguous numeric dates (`"01/02/2020"`):** Avoid guessing between `MM/DD/YYYY` and `DD/MM/YYYY`—stick to unambiguous formats (ISO `YYYY-MM-DD`, named months like `"Aug 1, 1965"` / `"1 Aug 1965"`, `YYYY-MM`, and 4-digit year extraction) so dates are never silently transposed.
- **Over-broad genre keywords:** Beware short words like `"dark"` or `"ya"` matching unintended words if not word-padded (`" ya "` won't match `"maya"`, and `" dark "` won't match `"darkness"` unless you explicitly include `"darkness"`). Always keep word-padded matching!
- **Offline CLI smoke check:** `agent_check.py` runs `main.py` with `"q\n"` and no `GOOGLE_BOOKS_API_KEY`. Keep `GoogleBooksClient()` non-failing when `GOOGLE_BOOKS_API_KEY` is absent.
- **Comma-splitting manual authors:** Always split manual authors on `;`, never `,`, so `"Herbert, Frank"` isn't split in half.

# Testing

### Validation Approach
Fast offline `pytest` unit tests (pure normalizer tests, stub `BookProvider`s, in-memory SQLite `:memory:`, `monkeypatch` for `builtins.input`) plus a live CLI smoke test verifying Open Library, Google Books fallback, and manual entry.

### Key Scenarios
- **Date normalization:** `"August 1, 1965"` and `"1965-08-01"` both normalize to `"1965-08-01"`; `"Aug 1965"` → `"1965-08"`; `"c1965"` / `"[1954.]"` → `"1954"` / `"1965"`; `"n.d."` → `None`.
- **Cross-provider genre parity:** Google Books `"grim"` / `"Fiction / Horror / General"` and Open Library `"Dark"`, `"Gothic"` both normalize to `["Horror & Dark"]`; Open Library `["Fiction", "Science Fiction"]` and Google Books `["Fiction / Science Fiction / General"]` both normalize to `["Science Fiction"]`; multiple genres return sorted alphabetically.
- **Provider parity (`normalize_book`):** Equivalent Open Library and Google Books payloads for the same ISBN produce matching `isbn`, `title`, `authors`, `genres`, and `publish_date`.
- **Fallback chain:** Local DB hit (0 external calls) → Open Library hit (0 Google Books calls, cached in DB) → Google Books fallback (cached in DB) → Manual entry (normalized, saved to DB, cached on next query).

### Edge Cases
- Invalid calendar dates (`"2024-02-30"`, `"2024-13-01"`) do not produce invalid ISO strings (either fall back to `"2024"` or return `None`—pick one behavior and test it).
- Year strings outside plausible bounds or non-date numbers (`"99999"`, `"1st edition"`) return `None`.
- Redundant broad parents (`["Fiction", "Non-Fiction", "Fantasy", "History"]`) prune `"Fiction"` and `"Non-Fiction"`, leaving `["Fantasy", "History & Biography"]`.
- Invalid ISBN passed to `FallbackBookProvider` returns `None` with zero calls to any provider.
- Manual entry declined (`""`, `"n"`), blank title cancel, and `Ctrl+C` / `EOFError` mid-prompt all behave cleanly without saving or crashing.

# Delivery Steps

### ☑ Step 1: Upgrade `src/core/normalizers.py` for Filterable-Field Parity
Every filterable/sortable field (`isbn`, `title`, `authors`, `genres`, `publish_date`) normalizes deterministically via stdlib-only helpers.
- Add `normalize_title`, `normalize_publish_date`, and `normalize_book`.
- Expand `normalize_genres` with cross-provider synonyms (e.g., `"grim"`/`"dark"`/`"gothic"`/`"horror"`), redundant broad-parent pruning, and deterministic sorting.
- Update and expand `tests/test_normalizers.py`.

### ☑ Step 2: Implement `FallbackBookProvider` & Apply `normalize_book` to Both Providers
`Local DB -> Open Library -> Google Books` works in order and returns uniform metadata from either API.
- Create `src/core/providers.py` with `FallbackBookProvider(BookProvider)`.
- Apply `normalize_book(...)` in `src/infrastructure/open_library.py` and `src/infrastructure/google_books.py`.
- Add `tests/test_providers.py` and update `tests/test_open_library.py` & `tests/test_google_books.py`.

### ☑ Step 3: Wire Fallback Chain & Manual Entry into `main.py`
The CLI resolves books through the full fallback chain and offers normalized manual entry on a total miss.
- Add `prompt_manual_book(isbn: str) -> Book | None` in `main.py`.
- Update `run_cli` and `main()` to use `CachedBookProvider(FallbackBookProvider([open_library, google_books]), repository)` and close all resources via `with`.
- Add CLI manual-entry tests in `tests/test_main.py`.

### ☑ Step 4: Verify, Update Plan & Open PR
All automated gates pass on `feat/fallback-chain`.
- Register `src/core/providers.py` in `skills/verify-and-build/scripts/agent_check.py`.
- Run `uv run python skills/verify-and-build/scripts/agent_check.py`.
- Mark Increment `4.3` complete (`[x]`) in `docs/PLAN.md` and check off this guide.
- Commit, push `feat/fallback-chain`, and open a PR targeting `main` (squash/rebase merge).
