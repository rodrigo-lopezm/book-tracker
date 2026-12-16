# Requirements

> **Historical Milestone Design Guide:** This document captures the original design notes for Milestone 5.1. For current end-to-end architecture, schema, API contracts, and deployment instructions, see [`AGENTS.md`](../../AGENTS.md), [`README.md`](../../README.md), and [`docs/PLAN.md`](../PLAN.md).

### Overview & Goals
Milestone 5.1 introduces a first-class **Works vs. Editions** relational model across `src/core/`, `OpenLibraryClient`, `GoogleBooksClient`, and `SQLiteBookRepository`. A **Work** represents the canonical literary piece (e.g., *1984* or *The Hobbit* regardless of language or publisher), while an **Edition** (`books_catalog`) represents a specific ISBN printing with its own language, publisher/editorial, publish date, and cover image. Separating them enables accurate work-level rankings and reading stats without losing exact ISBN edition fidelity.

### Scope
**In scope**
- [x] Domain models in `src/core/models.py`:
  - Extend `Book` (edition) with `language: str | None = None` and `publisher: str | None = None` (keeping `work_id: str | None = None` as the canonical external work key).
  - Add `Work` (`id`, `external_key`, `match_key`, `canonical_title`, `authors`, `genres`, `first_publish_date`) and `WorkRanking` (`work`, `edition_count`, `tracked_editions`, `best_rating`, `average_rating`, `total_rereads`, `isbns`).
- [x] Pure normalizers in `src/core/normalizers.py`:
  - `normalize_language(raw: str | None) -> str | None`: maps Open Library keys (`"/languages/eng"`, `"/languages/spa"`), ISO 639-2/B/T 3-letter codes, and BCP-47 tags (`"en-US"`, `"es-ES"`) to lowercase ISO 639-1 2-letter codes (`"en"`, `"es"`, `"fr"`, etc.).
  - `normalize_publisher(raw: str | None) -> str | None`: collapses internal whitespace, trims edge punctuation/spaces, returns `None` when blank.
  - `normalize_work_key(raw: str | None) -> str | None`: canonicalizes provider work IDs (e.g., `"/works/OL262758W"` → `"openlibrary:/works/OL262758W"`).
  - `build_work_match_key(title: str | None, authors: Sequence[str | None] | None) -> str`: builds a deterministic cross-provider matching fingerprint (accent-stripped, lowercase, strips subtitles after `:` and parenthetical edition noise, strips leading English/Spanish articles, paired with normalized primary author; returns `""` when title is missing/`"Unknown title"` or authors are empty so untitled books never falsely collide).
  - Update `normalize_book(book: Book) -> Book` to normalize `language`, `publisher`, and `work_id` alongside existing fields.
- [x] Provider extraction updates:
  - `OpenLibraryClient`: extract `"works"[0]["key"]`, `"languages"[0]["key"]`, and `"publishers"[0]`.
  - `GoogleBooksClient`: extract `"language"` and `"publisher"`.
- [x] Additive SQLite schema & auto-migration in `src/infrastructure/database.py`:
  - Add `works` table (`id`, `external_key UNIQUE`, `match_key`, `canonical_title`, `authors`, `genres`, `first_publish_date`, `created_at`) plus indexes on `match_key` and `books_catalog.work_id`.
  - Keep `books_catalog` as the editions table and add `work_id INTEGER REFERENCES works(id)`, `language TEXT`, and `publisher TEXT`, auto-migrating existing local `data/books.db` tables via `PRAGMA table_info` + `ALTER TABLE` and backfilling `works` rows for pre-existing editions.
  - Implement **Dual-Key Work Resolution** with automatic `external_key` backfill inside `save_book(book)`.
  - Keep `user_books.book_id` referencing `books_catalog(id)` (edition-level tracking) while adding work-level APIs: `get_work_by_id`, `list_works`, `get_work_editions`, `link_edition_to_work`, `merge_works`, and `list_user_work_rankings(user_id)`.
- [x] Minimal CLI touch in `main.py`: include `Language` and `Publisher` lines in `format_book()` only when present.
- [x] Unit, mocked HTTP, legacy-DB upgrade, and SQLite integration tests.

**Out of scope**
- Extra network lookups to Open Library's Search API when Google Books omits a work key.
- New CLI menus for browsing or merging works (reserved for FastAPI in 5.2 and the Stitch web UI in Milestone 6).
- FastAPI endpoints, pagination/filtering endpoints, or PostgreSQL switching (Increments 5.2–5.4).

### Functional Requirements
- **Dual-Key Work Resolution on `save_book(book)`:**
  1. If `book.work_id` (normalized `external_key`, e.g. `openlibrary:/works/OL262758W`) is present, look up `works WHERE external_key = ?`.
     - If found, link the edition to that work (and merge any newly discovered genres or earlier `first_publish_date`).
  2. Otherwise (or if Step 1 missed), compute `match_key = build_work_match_key(book.title, book.authors)`. If `match_key` is non-empty, look up `works WHERE match_key = ?`.
     - If found, link the edition to that existing work — and if the incoming edition has an `external_key` while the existing `works` row has `external_key IS NULL`, **backfill `works.external_key`** so future translated Open Library editions automatically converge onto the same work.
  3. If neither matched, insert a new `works` row and link the edition to it.
- **Explicit edition linking & work merging (zero-false-positive escape hatch):**
  - `link_edition_to_work(isbn: str, target_work_id: int) -> None`: validates ISBN and target work existence, reassigns `books_catalog.work_id`, enriches target work metadata (genres, earliest publish date, `external_key` if missing), and deletes the previous work if it has zero remaining editions.
  - `merge_works(source_work_id: int, target_work_id: int) -> Work`: moves all editions from `source_work_id` into `target_work_id`, preserves `external_key` if target lacked one, unions canonical genres, keeps the earliest `first_publish_date`, and deletes the orphaned source work inside a single transaction.
- **Work-level ranking aggregation (`list_user_work_rankings(user_id)`):**
  - Aggregates `user_books` joined through `books_catalog` to `works` grouped by `works.id` for `user_id`.
  - Computes `edition_count` (total editions in catalog for that work), `tracked_editions` (how many editions of that work the user tracks), `best_rating` (`MAX(rating)`), `average_rating` (`AVG(rating)`), `total_rereads` (`SUM(rereads)`), and sorted `isbns` tracked by that user.
  - Orders ranked works deterministically (rated works first by `best_rating DESC`, `average_rating DESC`, then `canonical_title COLLATE NOCASE ASC`).
- **Legacy `data/books.db` safety:**
  - Opening a Milestone 3 or 4 `data/books.db` automatically adds `language`, `publisher`, and `work_id` columns to `books_catalog` and creates/links `works` rows for any existing editions with `work_id IS NULL` without losing catalog rows, FTS5 search, or `user_books` data.

# Technical Design

### Current Implementation
- `src/core/models.py` defines `Book` (which already carries `work_id: str | None = None`, currently unused by providers and SQLite) and `UserBook`.
- `src/core/normalizers.py` normalizes `isbn`, `title`, `authors`, `genres`, `publish_date`, and `cover_url` via `normalize_book`.
- `src/infrastructure/open_library.py` parses `/isbn/{isbn}.json` for `title`, `authors`, `publish_date`, `subjects`, and `covers` — ignoring `works`, `languages`, and `publishers`.
- `src/infrastructure/google_books.py` parses `volumeInfo` for `title`, `authors`, `categories`, `publishedDate`, and `imageLinks` — ignoring `language` and `publisher`.
- `src/infrastructure/database.py` stores only `books_catalog` and `user_books` with no `works` table and no `language`/`publisher`/`work_id` columns.

### Key Decisions
- **Why Dual-Key Resolution + Explicit Merge (not fuzzy title guessing):**
  - Open Library's `works[0].key` already groups cross-language editions (*The Hobbit* + *El Hobbit* → `/works/OL262758W`).
  - Matching by normalized `(title, primary_author)` `match_key` bridges Google Books ↔ Open Library ↔ manual entries in the same language and backfills `external_key` whenever Open Library later encounters the same work.
  - Refusing to match on author-only prevents catastrophic false merges (e.g., merging *1984* and *Animal Farm* because both are by George Orwell). Rare Google-only translated pairs are handled cleanly via `link_edition_to_work` / `merge_works`.
- **Keep `books_catalog` table name (additive migration):**
  - Existing FTS5 virtual table (`books_catalog_fts`), triggers, `user_books.book_id` FK, and all existing tests keep working untouched.
  - On repository init, inspect `PRAGMA table_info(books_catalog)` and run `ALTER TABLE books_catalog ADD COLUMN ...` for any missing column (`work_id`, `language`, `publisher`), create `idx_books_catalog_work_id`, and backfill any rows where `work_id IS NULL`.
- **Work metadata enrichment (never destructive):**
  - When a new edition joins an existing `works` row, union canonical `genres` (sorted) and keep the lexicographically earliest non-`None` `first_publish_date` (e.g., `"1937"` beats `"2012-08-14"`), while preserving the original `canonical_title`.
- **Keep `Book` domain dataclass clean:**
  - `Book.work_id` stores the normalized external work key (`"openlibrary:/works/..."` or `None`) returned by providers and preserved on round-trip from `works.external_key`.
  - Database-assigned integer IDs live on `Work.id` (returned by `get_work_by_id`, `get_work_for_isbn`, `list_works`, `list_user_work_rankings`) so pure provider/normalizer unit tests never depend on database row IDs.
- **Edition-level `user_books` FK + Work-level aggregation:**
  - `user_books.book_id` remains linked to the specific ISBN edition (`books_catalog.id`), preserving exact cover/language/editorial/ISBN provenance while work rankings aggregate cleanly across editions.

### Guided Steps (what to build, no code)
1. **Extend domain models (`src/core/models.py`):**
   - Add `language: str | None = None` and `publisher: str | None = None` to `Book`.
   - Add `Work` and `WorkRanking` dataclasses.
2. **Add edition & work normalizers (`src/core/normalizers.py`):**
   - Implement `normalize_language`, `normalize_publisher`, `normalize_work_key`, and `build_work_match_key`.
   - Wire `language`, `publisher`, and `work_id` into `normalize_book`.
   - Add thorough unit tests in `tests/test_normalizers.py`.
3. **Extract edition & work metadata in both providers (`src/infrastructure/open_library.py`, `src/infrastructure/google_books.py`):**
   - In `OpenLibraryClient.get_by_isbn`, extract `works[0]["key"]`, `languages[0]["key"]`, and `publishers[0]` defensively (guarding against non-list/non-dict/empty entries).
   - In `GoogleBooksClient.get_by_isbn`, extract `language` and `publisher` defensively.
   - Update mocked HTTP tests in `tests/test_open_library.py`, `tests/test_google_books.py`, and `tests/test_providers.py`.
4. **Implement `works` table, migration, dual-key resolution, merge & rankings (`src/infrastructure/database.py`):**
   - Add `works` table + `idx_works_match_key` to `_SCHEMA`.
   - Add `_ensure_edition_columns_and_backfill()` in `SQLiteBookRepository.__init__` to safely add missing `work_id`/`language`/`publisher` columns to existing DBs, create `idx_books_catalog_work_id`, and backfill `works` for legacy rows.
   - Update `save_book` to resolve/create/enrich the `works` row via Dual-Key Resolution (`external_key` → `match_key` + backfill → insert) and persist `work_id`, `language`, and `publisher`.
   - Update `_book_from_row` and catalog queries (`get_book_by_isbn`, `search_by_title`, `_USER_BOOK_SELECT`) to left-join `works.external_key` and populate `Book.work_id`, `Book.language`, and `Book.publisher`.
   - Add `get_work_by_id`, `get_work_for_isbn`, `list_works`, `get_work_editions`, `link_edition_to_work`, `merge_works`, and `list_user_work_rankings`.
   - Add integration & legacy-migration tests in `tests/test_database.py`.
5. **Minimal CLI formatting update (`main.py`):**
   - Display `Language: ...` and `Publisher: ...` in `format_book()` only when non-`None` so existing unknown-field tests remain clean and minimal.
   - Add a small assertion in `tests/test_main.py`.
6. **Verify & wrap up:**
   - Run `uv run python skills/verify-and-build/scripts/agent_check.py`.
   - Mark Increment `5.1` complete (`[x]`) in `docs/PLAN.md` and check off this guide.

### Risks
- **SQLite `ALTER TABLE ... ADD COLUMN` with `UNIQUE` or `NOT NULL`:** SQLite rejects `ADD COLUMN ... UNIQUE` on existing tables. Keep `work_id`, `language`, and `publisher` nullable in `ALTER TABLE` (using a separate `CREATE INDEX IF NOT EXISTS idx_books_catalog_work_id`) and enforce work linkage in Python during `save_book` and legacy backfill.
- **`match_key` collisions on generic or missing titles:** If a book has `title="Unknown title"` or empty `authors`, `build_work_match_key` MUST return `""` and skip `match_key` lookup so unrelated incomplete records never merge into one work.
- **Conflicting `external_key` during `merge_works`:** If both `source_work` and `target_work` have distinct non-`None` `external_key` values, preserve `target_work.external_key` cleanly (clearing or dropping `source_work` on delete avoids `UNIQUE` conflicts).
- **Existing `Book(...)` equality tests:** Because `language`, `publisher`, and `work_id` all default to `None` on `Book`, existing tests that construct `Book` without them stay intact—only tests whose mocked Open Library / Google Books payloads include `works`/`languages`/`publishers`/`language`/`publisher` need updated assertions.

# Testing

### Validation Approach
Pure unit tests for all new normalizers, mocked HTTP tests for both API clients, and comprehensive in-memory + temporary-file SQLite integration tests verifying dual-key convergence, backfill, explicit merge/re-link, orphan cleanup, work rankings, and Milestone 3/4 DB upgrades.

### Key Scenarios
- **Language & key normalization:** `"/languages/eng"` and `"en-US"` both → `"en"`; `"/languages/spa"` and `"es-ES"` both → `"es"`; `"/works/OL262758W"` → `"openlibrary:/works/OL262758W"`.
- **Match key parity:** `"The Hobbit: Or There and Back Again"` + `["Tolkien, J. R. R."]` and `"Hobbit (Illustrated Edition)"` + `["J. R. R. Tolkien"]` produce the exact same `match_key`.
- **Cross-provider convergence + backfill:**
  1. Save Google Books *Dune* (no `work_id`, `language="en"`) → creates Work #1 (`external_key=None`).
  2. Save Open Library *Dune* (different ISBN, `work_id="openlibrary:/works/OL893415W"`, `language="en"`) → matches Work #1 via `match_key`, backfills `external_key="openlibrary:/works/OL893415W"`.
  3. Save Open Library *Duna* (different ISBN, Spanish title, same `work_id="openlibrary:/works/OL893415W"`, `language="es"`) → matches Work #1 via `external_key`.
  - Result: 1 `Work`, 3 `editions` (`en`, `en`, `es`).
- **Explicit merge & re-link:** `merge_works(source_id, target_id)` moves all editions, unions genres, preserves `external_key` if target had `None`, and deletes the empty source work; `link_edition_to_work(isbn, target_id)` re-links a single edition and deletes the old work if orphaned.
- **Work-level rankings:** User rates English *1984* `5/5` (1 reread) and Spanish *1984* `4/5` (2 rereads) → `list_user_work_rankings("local")` returns 1 `WorkRanking` for *1984* with `tracked_editions=2`, `best_rating=5`, `average_rating=4.5`, `total_rereads=3`.
- **Legacy DB upgrade:** Opening a Milestone 4 SQLite DB (without `works` table or edition columns) migrates cleanly and backfills `works` for existing books while preserving `user_books` and FTS5 search.

### Edge Cases
- Two books with `"Unknown title"` or empty `authors` get separate `works` rows (never falsely merged on empty `match_key`).
- Two different books by the same author (*1984* and *Animal Farm* by George Orwell) get distinct `works` rows.
- `merge_works(work_id, work_id)` (self-merge) is a safe no-op returning the work; non-existent work IDs or invalid ISBNs raise `ValueError`.
- `link_edition_to_work` does NOT delete the old work if other editions still belong to it.

# Delivery Steps

### ☑ Step 1: Domain Models & Edition/Work Normalizers (`src/core/`)
Define pure, provider-independent contracts for works and editions.
- Add `language`, `publisher` to `Book`, plus `Work` and `WorkRanking` in `src/core/models.py`.
- Implement `normalize_language`, `normalize_publisher`, `normalize_work_key`, `build_work_match_key`, and update `normalize_book` in `src/core/normalizers.py`.
- Add unit tests in `tests/test_normalizers.py`.

### ☑ Step 2: Provider Extraction (`OpenLibraryClient` & `GoogleBooksClient`)
Capture edition and work metadata uniformly from both external APIs.
- Extract `works[0]["key"]`, `languages[0]["key"]`, and `publishers[0]` in `src/infrastructure/open_library.py`.
- Extract `language` and `publisher` in `src/infrastructure/google_books.py`.
- Update tests in `tests/test_open_library.py`, `tests/test_google_books.py`, and `tests/test_providers.py`.

### ☑ Step 3: SQLite `works` Layer, Auto-Migration & Rankings (`src/infrastructure/database.py`)
Build the permanent relational backbone for Milestone 5's API.
- Add `works` table, additive migration for `books_catalog` (`work_id`, `language`, `publisher`), and backfill for legacy DBs.
- Implement Dual-Key Resolution in `save_book` plus `get_work_by_id`, `get_work_for_isbn`, `list_works`, `get_work_editions`, `link_edition_to_work`, `merge_works`, and `list_user_work_rankings`.
- Add integration & upgrade tests in `tests/test_database.py`.

### ☑ Step 4: Minimal CLI Display, Verification & PR
Keep `main.py` thin and verify all automated gates pass on `feat/works-editions`.
- Optionally display `Language` and `Publisher` in `format_book()` when present, with tests in `tests/test_main.py`.
- Run `uv run python skills/verify-and-build/scripts/agent_check.py`.
- Mark Increment `5.1` complete (`[x]`) in `docs/PLAN.md` and check off this guide.
- Commit, push `feat/works-editions`, and open a PR targeting `main` (squash/rebase merge).
