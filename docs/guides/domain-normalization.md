# Requirements

> **Historical Milestone Design Guide:** This document captures the original design notes for Milestone 4.1. For current end-to-end architecture, schema, API contracts, and deployment instructions, see [`AGENTS.md`](../../AGENTS.md), [`README.md`](../../README.md), and [`docs/PLAN.md`](../PLAN.md).

### Overview & Goals
Milestone 4.1 adds pure data-normalization helpers and personal reading validation rules in `src/core/`. Its goal is to standardize messy metadata coming from external book APIs (author names and subject/BISAC tags) and establish strict domain constraints for reading records (`status`, `rating`, `rereads`) before wiring Google Books, the fallback chain, or CLI persistence in Increments 4.2–4.4.

### Scope
**In scope**
- [x] Pure author name normalization (whitespace cleanup, `"Last, First"` flipping, order-preserving deduplication).
- [x] Pure genre/subject mapping from raw Open Library subjects and Google Books BISAC paths to a finite canonical genre list.
- [x] Domain validation/constants for reading statuses (`to_read`, `reading`, `completed`, `abandoned`), ratings, and rereads.
- [x] *(Optional decision)* Pure ISBN-10 → ISBN-13 canonicalization helper in `src/core/utils.py`.
- [x] Pure unit tests in `tests/` (no network, no SQLite).

**Out of scope**
- Implementing `GoogleBooksClient` (Increment 4.2).
- Wiring the `Local DB -> Open Library -> Google Books -> Manual Entry` fallback chain (Increment 4.3).
- Modifying `SQLiteBookRepository` or `main.py` prompts for reading records (Increment 4.4).
- Modifying `OpenLibraryClient` unless explicitly syncing normalization later.

### Functional Requirements
- **Author normalization:**
  - Strip leading/trailing whitespace and collapse repeated internal spaces (`"  Frank   Herbert "` → `"Frank Herbert"`).
  - Flip single-comma `"Last, First"` strings into `"First Last"` (`"Herbert, Frank"` → `"Frank Herbert"`).
  - Ignore empty/`None` entries and deduplicate authors while preserving original order (case-insensitive or exact after normalization).
- **Genre normalization:**
  - Normalize case, accents, and punctuation before matching (e.g., `"Fiction / Science Fiction / Cyberpunk"` → `"Science Fiction"`).
  - Discard noisy metadata tags commonly returned by Open Library (e.g., `"Protected DAISY"`, `"In library"`, `"Accessible book"`, `"OverDrive"`).
  - Map matched inputs into a small canonical genre list, deduplicated and order-preserved, with a safe fallback (e.g., `"Other"` or empty list when only noise was supplied—decide and test consistently).
- **Reading record rules:**
  - Only allow the four canonical reading statuses: `"to_read"`, `"reading"`, `"completed"`, `"abandoned"`.
  - Validate optional ratings within an explicit integer range (`0` to `10` half-star steps, where `10` = 5 stars; allowing `None` when unrated).
  - Reject negative reread counts (`rereads >= 0`, matching the existing `CHECK (rereads >= 0)` constraint in `src/infrastructure/database.py`).
- **ISBN-10 → ISBN-13 (if included in 4.1):**
  - Convert a valid 10-digit ISBN to its 13-digit `978...` equivalent with a recalculated modulo-10 check digit; pass through valid 13-digit ISBNs unchanged; raise `ValueError` on invalid input.

# Technical Design

### Current Implementation
- `src/core/models.py` defines the `Book` dataclass (`isbn`, `title`, `authors: list[str | None]`, `genres: list[str] | None`, `publish_date`, `work_id`, `cover_url`, `literary_form`).
- `src/core/utils.py` implements `clean_isbn(raw_isbn)`, `_validate_isbn10(isbn)`, `_validate_isbn13(isbn)`, and `validate_isbn(isbn)`.
- `src/core/errors.py` defines `ConfigurationError(ValueError)`.
- `src/infrastructure/open_library.py` currently passes raw `data.get("subjects", [])` directly into `Book.genres` and raw `author` names into `Book.authors`.
- `src/infrastructure/database.py` stores `user_books` with `status TEXT`, `rating INTEGER`, and `rereads INTEGER NOT NULL DEFAULT 0 CHECK (rereads >= 0)`.

### Key Decisions
- **Keep `src/core/` pure:** Put normalization and validation logic in `src/core/` (for example, a new `src/core/normalizers.py` for author/genre helpers and reading-validation helpers in `src/core/models.py` or `src/core/validators.py`) so `src/core/utils.py` stays focused on ISBNs. Use only the Python standard library (e.g., `unicodedata`, `re`, `typing.Literal`).
- **Handle single-comma `"Last, First"` carefully:** Only flip when there is **exactly one** comma and both sides are non-empty after stripping (`"Tolkien, J. R. R."` → `"J. R. R. Tolkien"`). Strings with 0 commas or 2+ commas (e.g., `"Smith, John, Jr."`) should not be mangled—normalize whitespace and keep them intact or handle explicitly.
- **Canonical genre taxonomy & matching order:** Define an explicit tuple/dict of canonical genres (aligned with `skills/book-api-normalizer/SKILL.md`), such as:
  - `Science Fiction`, `Fantasy`, `Mystery & Thriller`, `History & Biography`, `Finance & Business`, `Technology`, `Classics`, `Non-Fiction`, `Fiction`, `Other`.
  - Match **more specific** keywords before broader ones (e.g., check `"non-fiction"` / `"nonfiction"` and `"science fiction"` **before** `"fiction"`, because `"non-fiction"` contains the substring `"fiction"`!).
  - Split hierarchical BISAC paths (e.g., `"Fiction / Science Fiction / Cyberpunk"`) on `"/"` or examine segments from most specific to general so `"Science Fiction"` wins over `"Fiction"`.
- **Fail loudly vs. normalize gracefully:**
  - Author and genre normalizers are **best-effort cleansers**: handle `None` or empty lists gracefully without crashing.
  - Reading-status and rating validators are **domain guards**: raise `ValueError` (with clear messages) on invalid statuses, out-of-range ratings, booleans passed as `int` (`isinstance(rating, bool)` is `True` in Python!), or negative `rereads`.
- **Defer DB/provider wiring if adopting `to_isbn13`:** If you implement `to_isbn13()` in 4.1, keep it as a pure tested helper in `src/core/utils.py` for now. Remember that `CachedBookProvider.get_by_isbn` compares `clean_isbn(book.isbn) != cleaned_isbn`, so database/provider canonicalization should be wired together carefully in a later step.

### Guided Steps (what to build, no code)
1. **Create a feature branch:** From up-to-date `main`, run `git checkout -b feat/domain-normalization`.
2. **Design author normalization (`src/core/normalizers.py`):**
   - Write a helper `normalize_author(raw: str) -> str` that collapses whitespace, trims surrounding punctuation/spaces, and flips a single `"Last, First"` comma into `"First Last"`.
   - Write `normalize_authors(authors: Sequence[str | None] | None) -> list[str]` that skips `None`/blank values, normalizes each entry, and deduplicates while preserving first-seen order.
3. **Design genre/subject normalization (`src/core/normalizers.py`):**
   - Write a small helper using `unicodedata.normalize("NFKD", ...)` to lowercase and strip accents.
   - Define a noise filter set/patterns (e.g., `"protected daisy"`, `"in library"`, `"accessible book"`, `"large type books"`) and skip matching tags.
   - Map cleaned tags/BISAC segments to your canonical genre list, matching specific categories (`"science fiction"`, `"non-fiction"`) before generic ones (`"fiction"`).
   - Write `normalize_genres(raw_genres: Sequence[str] | None) -> list[str]` that deduplicates canonical genres while preserving order (decide whether unrecognized non-noise tags map to `"Other"` or are omitted).
4. **Define reading-record constants & validators (`src/core/models.py` or `src/core/validators.py`):**
   - Define `ReadingStatus = Literal["to_read", "reading", "completed", "abandoned"]` and `VALID_READING_STATUSES`.
   - Add `validate_reading_status(status: str) -> ReadingStatus` (strip/lowercase if desired, or require exact match; raise `ValueError` otherwise).
   - Add `validate_rating(rating: int | None) -> int | None` (reject `bool`, reject values outside `0..10`, allow `None`).
   - Add `validate_rereads(rereads: int) -> int` (reject `bool` and negative integers).
5. ***(Optional)* Add ISBN-10 → ISBN-13 conversion (`src/core/utils.py`):**
   - Write `to_isbn13(raw_isbn: str) -> str`: clean and validate with `validate_isbn`, return as-is if already 13 digits, or take `"978" + isbn10[:9]` and compute the 13th check digit using alternating `1`/`3` weights mod 10 (`(10 - (weighted_sum % 10)) % 10`).
6. **Write pure unit tests (`tests/test_normalizers.py` and/or `tests/test_utils.py`):**
   - Parameterize tests heavily with `@pytest.mark.parametrize` just like `tests/test_utils.py`.
7. **Run the verification gate:** Run `uv run python skills/verify-and-build/scripts/agent_check.py` (check if you want `agent_check.py` to also import any new `src.core.*` module you add).
8. **Update `docs/PLAN.md`:** Mark Increment `4.1` as `[x]` once all tests and checks pass.

### Risks
- **Substring collision in genre mapping:** Checking `"fiction" in tag` before `"non-fiction"` or `"science fiction"` will misclassify almost everything as `"Fiction"`. Always check specific phrases first (or use word-boundary regexes / segment matching).
- **Python `bool` is an `int` subclass:** `isinstance(True, int)` is `True` (and `0 <= True <= 10` is `True`!). Explicitly reject `isinstance(value, bool)` in `validate_rating` and `validate_rereads`.
- **Over-aggressive comma flipping:** Flipping `"O'Reilly, Tim"` works, while `"First, Middle, Last"` or empty `" , "` shouldn't produce broken strings like `", First"` or `" "`.
- **Accidental scope creep:** Don't touch `database.py`, `open_library.py`, or `main.py` in 4.1—keep this increment strictly pure and easy to review.

# Testing

### Validation Approach
Pure `pytest` unit tests only—no network calls, no `.env` dependency, and no SQLite setup.

### Key Scenarios
- `"Herbert, Frank"` → `"Frank Herbert"`; `"  J. R. R.   Tolkien "` → `"J. R. R. Tolkien"`.
- Duplicate authors (`["Herbert, Frank", "Frank Herbert"]`) collapse to `["Frank Herbert"]`.
- `"Fiction / Science Fiction / Cyberpunk"` → `["Science Fiction"]`.
- `"Non-Fiction / Business & Economics"` → `["Finance & Business"]` (or `"Non-Fiction"`, depending on your mapping order).
- Accented inputs like `"Ficción / Ciencia ficción"` normalize cleanly if you include Spanish/accented aliases, or strip accents consistently.
- Valid statuses (`to_read`, `reading`, `completed`, `abandoned`) and valid ratings (`None`, `0`, `1`, `10`) pass validation.

### Edge Cases
- `authors=None`, `authors=[]`, or `authors=[None, "   ", ""]` → `[]`.
- Single-comma edge cases: `"Cher"` (0 commas), `"Smith,"` (empty first name), `", John"` (empty last name), `"Doe, John, Jr."` (2 commas).
- Noisy Open Library tags (`"Protected DAISY"`, `"In library"`, `"Accessible book"`) are discarded rather than turning into `"Other"`.
- Invalid reading status (`"finished"`, `""`), out-of-range ratings (`11`, `-1`), `True`/`False` passed as rating or rereads, and `rereads=-1` all raise `ValueError`.
- *(If implementing `to_isbn13`)* Known ISBN-10/13 pairs (`044-117 271-7` → `9780441172719`, `080442957X` → `9780804429573`), plus invalid ISBNs raising `ValueError`.

# Delivery Steps

### ✓ Step 1: Author & Genre Normalizers in `src/core/`
Raw author lists and subject/BISAC strings normalize deterministically without external dependencies.
- Create `src/core/normalizers.py`.
- Implement `normalize_author`, `normalize_authors`, and `normalize_genres`.
- Add parameterized unit tests in `tests/test_normalizers.py`.

### ✓ Step 2: Reading Record Rules & Optional ISBN-13 Helper
Allowed reading statuses, ratings, and reread counts are enforced in `src/core/`.
- Add `VALID_READING_STATUSES`, `validate_reading_status`, `validate_rating`, and `validate_rereads` (in `src/core/models.py` or `src/core/validators.py`).
- *(Optional)* Add `to_isbn13` in `src/core/utils.py`.
- Add unit tests covering valid values, `None`, booleans, and `ValueError` edge cases.

### ✓ Step 3: Verify, Update Plan & Open PR
All checks pass cleanly on a dedicated feature branch.
- Run `uv run python skills/verify-and-build/scripts/agent_check.py`.
- Mark Increment `4.1` complete (`[x]`) in `docs/PLAN.md`.
- Commit with a Conventional Commit message (e.g., `feat(core): add metadata normalizers and reading validators`), push `feat/domain-normalization`, and open a PR targeting `main`.
