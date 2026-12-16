# Requirements

> **Historical Milestone Design Guide:** This document captures the original design notes for Milestone 4.4. For current end-to-end architecture, schema, API contracts, and deployment instructions, see [`AGENTS.md`](../../AGENTS.md), [`README.md`](../../README.md), and [`docs/PLAN.md`](../PLAN.md).

### Overview & Goals
Milestone 4.4 completes the Milestone 4 MVP by hardening the **personal reading records layer** (`src/core/` and `src/infrastructure/database.py`) so it is clean, validated, and ready for Milestone 5's FastAPI endpoints and Milestone 6's Stitch-based web UI. It fixes two existing database assumptions—missing `(user_id, book_id)` uniqueness and unvalidated `user_books` writes—and exposes a **minimal** CLI interface in `main.py` strictly as a thin smoke/usage wrapper over the repository.

### Scope
**In scope**
- [x] Pure domain model `UserBook` in `src/core/models.py` pairing a `Book` with personal tracking metadata (`id`, `user_id`, `book`, `status`, `rating`, `rereads`, `notes`, `read_date`).
- [x] Strict `read_date` validation helper (`validate_read_date`) in `src/core/validators.py` reusing the ISO-8601 date parser from `src/core/normalizers.py` (normalizing valid dates to `YYYY-MM-DD`, `YYYY-MM`, or `YYYY`, allowing `None`/blank, and rejecting non-blank unparseable dates with `ValueError`).
- [x] Hardened `SQLiteBookRepository` in `src/infrastructure/database.py`:
  - Enforce one tracking record per user per ISBN via `CREATE UNIQUE INDEX IF NOT EXISTS idx_user_books_user_book ON user_books(user_id, book_id)`.
  - Enforce domain validation (`validate_reading_status`, `validate_rating`, `validate_rereads`, `validate_read_date`, non-empty `user_id`, trimmed `notes`) on every `user_books` write.
  - Provide clean, API-ready repository methods: `save_user_book` (upsert), `get_user_book_by_isbn`, and `list_user_books` (plus hardened `add_user_book` and existing FTS5 `search_by_title`).
- [x] Minimal numbered CLI menu in `main.py` (`DEFAULT_USER_ID = "local"`):
  1. Lookup / Track by ISBN (existing fallback + manual-entry chain, followed by an optional tracking/update prompt).
  2. My Library (list tracked `UserBook` entries for `"local"`).
  3. Search Local Catalog by Title (FTS5 `search_by_title`).
  - `q` / blank line / `Ctrl+C` / `Ctrl+D` exits cleanly.
- [x] Unit and integration tests covering validation, uniqueness/upsert, user isolation, FTS5 search, and minimal CLI flows.

**Out of scope**
- Rich CLI UX: filtering/sorting flags, pagination prompts, record deletion, catalog editing, or CLI frameworks (`argparse`, `typer`, `rich`). Keep `main.py` intentionally light because the rich user experience belongs in the FastAPI + Stitch web UI (Milestones 5–6).
- `works` vs. `editions` schema split (Milestone 5).
- Multi-user authentication or environment-driven user switching (Milestones 5 & 7).

### Functional Requirements
- **Strict one-record-per-user-per-book invariant:**
  - A user has at most one `user_books` row per `books_catalog` book (`(user_id, book_id)` is unique); re-readings are represented by incrementing `rereads`.
  - Saving a reading record for an already-tracked `(user_id, book_id)` atomically updates the existing row (upsert) rather than inserting a duplicate.
- **Strict domain validation at the repository boundary:**
  - `user_id`: required, non-blank string (stripped).
  - `status`: required `ReadingStatus` (`to_read`, `reading`, `completed`, `abandoned`), defaulting to `"to_read"` when omitted.
  - `rating`: integer `0`–`10` (half-star steps; `10` = 5 stars), or `None`.
  - `rereads`: non-negative integer (`>= 0`), defaulting to `0`.
  - `read_date`: `None` or blank string → `None`; valid date string → normalized ISO-8601 prefix (`YYYY-MM-DD`, `YYYY-MM`, `YYYY`); non-blank invalid/ambiguous date → raises `ValueError`.
  - `notes`: optional string, trimmed (`""` → `None`).
- **API-ready read queries (multi-user safe):**
  - `get_user_book_by_isbn(user_id, isbn)` validates and canonicalizes ISBN-10/13 before querying, returning `UserBook | None`.
  - `list_user_books(user_id)` returns `list[UserBook]` scoped strictly to `user_id` with deterministic ordering (e.g., `books_catalog.title COLLATE NOCASE ASC, user_books.id ASC`).
  - `search_by_title(query)` continues to use parameterized SQLite FTS5 matching.
- **Thin CLI wrapper (`main.py`):**
  - Uses `DEFAULT_USER_ID = "local"` passed explicitly into repository methods—no user logic leaks into `SQLiteBookRepository`.
  - Keeps prompts brief, validates input cleanly without tracebacks, and exits gracefully on `q`, blank input, `Ctrl+C`, or `Ctrl+D`.

# Technical Design

### Current Implementation
- `src/core/models.py` defines only `Book`.
- `src/core/validators.py` defines `ReadingStatus`, `VALID_READING_STATUSES`, `validate_reading_status`, `validate_rating`, and `validate_rereads`—none of which are wired into `SQLiteBookRepository` yet.
- `src/core/normalizers.py` defines `normalize_publish_date(raw: str | None) -> str | None` (ISO-8601 full date, year-month, or year).
- `src/infrastructure/database.py` creates `books_catalog`, `user_books`, indexes, and `books_catalog_fts`, and exposes `save_book`, `get_book_by_isbn`, `add_user_book`, and `search_by_title`. However:
  - `user_books` lacks a `UNIQUE(user_id, book_id)` index.
  - `add_user_book` does not validate `status`, `rating`, `rereads`, or `read_date`, and allows `status=None`.
  - There are no read/update methods for `user_books`.
- `main.py` runs a single-prompt ISBN lookup loop using `CachedBookProvider(FallbackBookProvider([open_library, google_books]), repository)` and `prompt_manual_book`.

### Key Decisions
- **Design for FastAPI first, CLI second:** Put all invariants, normalization, and multi-user scoping inside `src/core/` and `SQLiteBookRepository`. That way Milestone 5's REST endpoints (`GET/POST/PUT /api/books`) can call `save_user_book`, `get_user_book_by_isbn`, `list_user_books`, and `search_by_title` directly without re-implementing business rules.
- **Reuse date normalization cleanly:** Extract/alias a shared `normalize_date(raw: str | None) -> str | None` in `src/core/normalizers.py` (with `normalize_publish_date` delegating to it so existing callers and tests stay untouched), then implement `validate_read_date(raw: str | None) -> str | None` in `src/core/validators.py`:
  - `None` or whitespace-only string → `None`.
  - Non-string → `ValueError`.
  - Non-blank string where `normalize_date(raw)` returns `None` → `ValueError`.
  - Otherwise return the normalized ISO-8601 string.
- **Schema evolution safe for existing `data/books.db`:** Because `CREATE TABLE IF NOT EXISTS` does not alter existing tables, add:
  - `CREATE UNIQUE INDEX IF NOT EXISTS idx_user_books_user_book ON user_books(user_id, book_id);`
  This enforces uniqueness on both fresh databases and existing local `data/books.db` files without needing a heavy migration framework.
- **Atomic upsert for `save_user_book`:** Use parameterized SQLite upsert:
  - `INSERT INTO user_books (user_id, book_id, status, rating, rereads, notes, read_date) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(user_id, book_id) DO UPDATE SET status = excluded.status, rating = excluded.rating, rereads = excluded.rereads, notes = excluded.notes, read_date = excluded.read_date`
  - Follow with a parameterized `SELECT id FROM user_books WHERE user_id = ? AND book_id = ?` so callers always receive the authoritative row `id`.
- **Keep `add_user_book` hardened & backwards-compatible:** Have `add_user_book` apply the exact same strict validation (defaulting `status="to_read"` when omitted) and insert/reject duplicates cleanly—or delegate to a shared `_validate_user_book_fields(...)` helper so there is only one validation path.
- **Thin, testable `main.py`:** Keep `run_cli` small with a 3-option numbered menu (`1`, `2`, `3`, `q`) and a compact `prompt_user_book(...)` helper. Do not over-engineer interactive field editors or fancy formatting—the CLI only needs to prove the end-to-end persistence loop works cleanly.

### Guided Steps (what to build, no code)
1. **Add `UserBook` model (`src/core/models.py`):**
   - Define a `@dataclass` `UserBook` with `id: int`, `user_id: str`, `book: Book`, `status: ReadingStatus`, `rating: int | None = None`, `rereads: int = 0`, `notes: str | None = None`, and `read_date: str | None = None`.
2. **Add shared date normalizer & `validate_read_date` (`src/core/normalizers.py`, `src/core/validators.py`):**
   - Expose `normalize_date(raw: str | None) -> str | None` in `src/core/normalizers.py` and keep `normalize_publish_date` calling it.
   - Add `validate_read_date(raw: str | None) -> str | None` in `src/core/validators.py` so blank/`None` returns `None`, valid dates return canonical ISO-8601 strings, and invalid non-blank dates raise `ValueError`.
3. **Harden `SQLiteBookRepository` (`src/infrastructure/database.py`):**
   - Add `CREATE UNIQUE INDEX IF NOT EXISTS idx_user_books_user_book ON user_books(user_id, book_id)` to `_SCHEMA`.
   - Create a private `_validate_user_book_fields(...)` helper calling `validate_reading_status`, `validate_rating`, `validate_rereads`, `validate_read_date`, plus stripping `user_id` (rejecting blank) and `notes` (`""` → `None`).
   - Update `add_user_book` to default `status: str = "to_read"` and run `_validate_user_book_fields(...)` before executing SQL.
   - Add `save_user_book(...) -> int` using parameterized `INSERT ... ON CONFLICT(user_id, book_id) DO UPDATE`.
   - Add `get_user_book_by_isbn(user_id: str, isbn: str) -> UserBook | None` joining `user_books` and `books_catalog` on canonical ISBN-13.
   - Add `list_user_books(user_id: str) -> list[UserBook]` joining `user_books` and `books_catalog`, ordered deterministically by `books_catalog.title COLLATE NOCASE ASC, user_books.id ASC`.
4. **Add the minimal numbered menu to `main.py`:**
   - Define `DEFAULT_USER_ID = "local"`.
   - Add a small formatter `format_user_book(record: UserBook) -> str` and a minimal `prompt_user_book(existing: UserBook | None = None) -> dict[...] | None` helper (accepting Enter to keep defaults/existing values, printing a short validation error and returning/re-prompting cleanly on bad input).
   - Update `run_cli` to present a concise menu:
     - `1` Lookup / Track by ISBN (uses existing provider + manual-entry flow, shows existing tracking record if any, optionally calls `save_user_book`).
     - `2` My Library (calls `list_user_books(DEFAULT_USER_ID)`).
     - `3` Search Local Catalog by Title (calls `search_by_title(query)`).
     - `q` / blank line quits with `"Goodbye."`.
   - Keep `main()` wiring unchanged except passing `repository` (or repository callbacks) cleanly into `run_cli`.
5. **Write focused tests:**
   - `tests/test_validators.py`: valid/blank/invalid cases for `validate_read_date`.
   - `tests/test_database.py`: update the `rereads=-1` validation test for `ValueError` (while optionally keeping a raw SQL test for the SQLite `CHECK` constraint), add tests for `UNIQUE(user_id, book_id)`, `save_user_book` upsert behavior, strict validation errors (`status`, `rating`, `rereads`, `read_date`), `get_user_book_by_isbn` (ISBN-10 and ISBN-13), `list_user_books`, and user isolation (`"local"` vs. `"other"`).
   - `tests/test_main.py`: menu navigation (`1`, `2`, `3`, invalid choice, `q`/blank/`Ctrl+C`/`EOFError`), tracking & updating a book, empty & populated library display, and local FTS5 title search.
6. **Verify & wrap up:**
   - Run `uv run python skills/verify-and-build/scripts/agent_check.py` (all 5 gates, including the offline `"q\n"` CLI smoke check).
   - Mark Increment `4.4` complete (`[x]`) in `docs/PLAN.md` and check off this guide.

### Risks
- **Existing local `data/books.db` with duplicate `(user_id, book_id)` rows:** Creating `idx_user_books_user_book` will fail if a local dev DB already contains duplicate rows. Unlikely today since the CLI never wrote to `user_books`, and trivially resolved locally by removing duplicate rows or recreating the ignored `data/books.db`.
- **Existing `test_database.py` expectation for `rereads=-1`:** Currently `test_add_user_book_validates_user_id_and_rereads_constraint` asserts `sqlite3.IntegrityError` because Python validation wasn't wired yet. Once `validate_rereads` runs before SQL, `add_user_book(..., rereads=-1)` raises `ValueError`—update that test intentionally and keep a direct SQL test if we want to prove the `CHECK` constraint still guards raw writes.
- **Offline CLI smoke check (`agent_check.py`):** Feeds `"q\n"` on stdin to `main.py` and asserts `"Goodbye."` appears with exit code `0`. Ensure the numbered menu still exits immediately on `q` or blank line.
- **Over-investing in `main.py`:** Resist adding submenus, field-by-field edit loops, or filtering arguments to the CLI—keep `main.py` thin so we move straight into Milestone 5 (FastAPI) and Milestone 6 (Stitch UI) cleanly.

# Testing

### Validation Approach
Prioritize fast, thorough unit and in-memory SQLite (`:memory:`) repository tests—since `src/core/` and `SQLiteBookRepository` are the permanent foundation for Milestones 5–6—paired with compact `monkeypatch` CLI tests covering the numbered menu and happy/error paths.

### Key Scenarios
- **Domain validation:** `validate_read_date` normalizes `"August 1, 2025"` → `"2025-08-01"`, `"2025-08"` → `"2025-08"`, `"2025"` → `"2025"`, `""` / `None` → `None`, and raises `ValueError` for `"2024-02-30"`, `"01/02/2020"`, or `"yesterday"`.
- **Repository upsert & uniqueness:** `save_user_book` inserts a new record on first call and updates status/rating/rereads/notes/read_date in place on second call for the same `(user_id, book_id)`, preserving the same row `id` and never duplicating rows.
- **Multi-user isolation:** `list_user_books("local")` and `get_user_book_by_isbn("local", isbn)` never return rows belonging to `"other_user"`.
- **ISBN-10/13 lookup parity:** Saving a catalog book + tracking record with ISBN-10 is retrievable via `get_user_book_by_isbn(user_id, isbn13)` and vice versa.
- **Minimal CLI smoke flows:** Menu `1` looks up/tracks and updates a book; menu `2` lists tracked books (or empty message); menu `3` runs FTS5 title search; `q`/blank/`Ctrl+C`/`EOFError` exits cleanly.

### Edge Cases
- Rejecting invalid `status` (e.g., `"finished"`), out-of-range `rating` (`11`, `-1`, `True`), negative `rereads` (`-1`, `False`), blank `user_id`, and unparseable `read_date` at the repository boundary.
- Calling `get_user_book_by_isbn` with an invalid ISBN returns `None` without querying SQLite.
- Tracking a book with only the default status (`"to_read"`) and blank optional fields stores `rating=None`, `rereads=0`, `notes=None`, `read_date=None`.
- Entering an unknown menu option prints a brief hint and re-prompts without crashing.

# Delivery Steps

### ☑ Step 1: Core Model & `read_date` Validation
Establish the permanent domain contract in `src/core/`.
- Add `UserBook` dataclass to `src/core/models.py`.
- Expose shared `normalize_date` in `src/core/normalizers.py` (with `normalize_publish_date` delegating to it).
- Add `validate_read_date` to `src/core/validators.py` and unit tests in `tests/test_validators.py`.

### ☑ Step 2: Harden `SQLiteBookRepository` (`src/infrastructure/database.py`)
Fix the uniqueness and validation gaps and expose API-ready persistence methods.
- Add `idx_user_books_user_book` unique index on `(user_id, book_id)`.
- Enforce domain validators on all `user_books` writes (`add_user_book`, `save_user_book`).
- Implement `save_user_book` (upsert), `get_user_book_by_isbn`, and `list_user_books`.
- Add thorough in-memory SQLite integration tests in `tests/test_database.py`.

### ☑ Step 3: Minimal CLI Menu Wrapper (`main.py`)
Expose a thin, disposable CLI wrapper for the Milestone 4 MVP.
- Add `DEFAULT_USER_ID = "local"`, `format_user_book`, and minimal `prompt_user_book`.
- Update `run_cli` with the 3-option numbered menu (`1. Lookup/Track`, `2. My Library`, `3. Search by Title`, `q. Quit`).
- Update and add compact CLI tests in `tests/test_main.py`.

### ☑ Step 4: Verify, Update Plan & Open PR
Ensure all automated checks pass on `feat/personal-reading-records`.
- Run `uv run python skills/verify-and-build/scripts/agent_check.py`.
- Mark Increment `4.4` complete (`[x]`) in `docs/PLAN.md` and check off this guide.
- Commit, push `feat/personal-reading-records`, and open a PR targeting `main` (squash/rebase merge).
