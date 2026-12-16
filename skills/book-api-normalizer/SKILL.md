---
name: book-api-normalizer
description: Rules and patterns for validating ISBNs, querying Open Library and Google Books via BookProvider with fallback, and normalizing authors and genres.
---

# Skill: Book API Normalizer & Fallback

Use this skill whenever you create or modify code in `src/core/` or `src/infrastructure/` related to ISBNs, book providers, or metadata normalization.

## 1. Local ISBN Validation (Before Any Network Call)
Implemented in `src/core/utils.py`:
1. `clean_isbn(raw)` strips ASCII hyphens (`-`), Unicode dashes (`\u2010`–`\u2015`, `\u2212`), and whitespace.
2. `validate_isbn(raw)` verifies exact length of **10** or **13** characters and checks the mathematical checksum:
   * **ISBN-13:** Must start with a valid GS1 Bookland prefix (`978` or `979`) with alternating weights $1$ and $3$, verifying $\sum_{i=1}^{13} w_i d_i \equiv 0 \pmod{10}$.
   * **ISBN-10:** Weights from $10$ down to $1$ (`'X'`/`'x'` = 10), verifying $\sum_{i=1}^{10} (11-i) d_i \equiv 0 \pmod{11}$.
3. Always validate before hitting the database or external APIs.
4. Normalize valid ISBN-10 values to **ISBN-13** consistently in `CachedBookProvider`, `SQLiteBookRepository`, `PostgresBookRepository`, and `frontend/src/utils/isbn.ts` so lookups and returned-ISBN validation match.

## 2. Provider Contract (`BookProvider`) & External Adapters
* All external providers must implement `BookProvider` in `src/core/interfaces.py` and return `Optional[Book]` (from `src/core/models.py`) passed through `normalize_book(...)`.
* **Primary Provider (`src/infrastructure/open_library.py`):**
  * Uses `GET https://openlibrary.org/isbn/{clean_isbn}.json?default=false`, resolves author keys via `GET {author_key}.json` (capped at `_MAX_AUTHOR_LOOKUPS = 8` within an 8s total lookup budget), extracts `works[0].key`, `languages[0].key`, `publishers[0]`, `physical_format`, bounded `number_of_pages` (`1 <= page_count <= MAX_PAGE_NUMBER`), `subjects`, cover URLs (`https://covers.openlibrary.org/b/id/{cover_id}-M.jpg`), and sets `source="open_library"`.
  * Enforces a non-default `USER_AGENT` loaded from `.env` (raises `ConfigurationError`, a `ValueError` subclass, at initialization if missing or default).
  * Uses `httpx` with explicit timeouts and redirect following; returns `None` cleanly on invalid ISBN or genuine `404` misses, and raises `ProviderUnavailableError` on upstream HTTP errors (`429`, `5xx`), timeouts, network failures, or malformed JSON payloads while logging at `WARNING`/`ERROR`.
* **Fallback Provider (`src/infrastructure/google_books.py`):**
  * Uses `GET https://www.googleapis.com/books/v1/volumes?q=isbn:{clean_isbn}` with `follow_redirects=False` (preventing `X-Goog-Api-Key` header leakage on unexpected redirects) and sends `GOOGLE_BOOKS_API_KEY` via the `X-Goog-Api-Key` header (never in URL query strings so logs never leak keys).
  * Selects the volume matching canonical ISBN-13 (falling back to the first item without conflicting ISBNs), extracts `title`, `authors`, `categories`, `publishedDate`, `language`, `publisher`, bounded `pageCount` (`1 <= page_count <= MAX_PAGE_NUMBER`), validated HTTP(S) `imageLinks` (upgraded to HTTPS), and sets `source="google_books"`; returns `None` on genuine misses and raises `ProviderUnavailableError` on upstream HTTP (`429`/`5xx`), network, or JSON errors.

## 3. Fallback Chain
Resolve in this strict order via `CachedBookProvider(FallbackBookProvider([open_library, google_books]), repository)`:
1. **Local Catalog (SQLite/PostgreSQL):** Look up by canonical ISBN-13 first. Return immediately if found.
2. **Open Library (`OpenLibraryClient`):** Primary external source. If it misses (`None`) or fails (`ProviderUnavailableError`), `FallbackBookProvider` automatically tries Google Books.
3. **Google Books (`GoogleBooksClient`):** Fallback when Open Library misses or fails. If no provider finds the book and at least one failed with `ProviderUnavailableError`, `FallbackBookProvider` raises `ProviderUnavailableError` (mapped to `503 Service Unavailable` in FastAPI so users know *why* lookup failed).
4. **Manual Entry:** Prompt the user to supply book metadata if all providers miss or are unavailable (or for ISBN-less manual entries with `isbn=None`, `source="manual"`, and `created_by_user_id` set to the creator).

## 4. Normalization Rules (`src/core/normalizers.py`)
* **Single Pipeline:** Always run provider and manual-entry `Book` objects through `normalize_book(book)` for cross-provider parity. Blank `isbn` values normalize to `None`.
* **Titles & Authors:** Collapse whitespace (`"Unknown title"` fallback); flip single-comma `"Last, First"` authors into `"First Last"` while preserving generational suffixes (`Jr.`, `Sr.`, `III`, `IV`, `Ph.D.`, etc. in `_AUTHOR_SUFFIXES`), strip edge punctuation (preserving trailing initials like `K.`), and deduplicate case-insensitively.
* **Dates (`normalize_date` / `normalize_publish_date`):** Locale-independent ISO-8601 prefixes (`YYYY-MM-DD`, `YYYY-MM`, `YYYY`), strictly returning `None` for impossible calendar dates or ambiguous numeric formats (`01/02/2020`).
* **Genres (`normalize_genres` & `normalize_genre_filter`):** Accent-stripped word-padded matching into a compact 12-genre canonical taxonomy (plus `"Other"` fallback on ingest), collapsing synonyms (e.g., `"grim"`/`"dark"`/`"gothic"`/`"horror"` → `"Horror & Dark"`), pruning redundant broad parents (`"Fiction"`/`"Non-Fiction"`), discarding noisy tags (`"Protected DAISY"`, `"In library"`), and returning deterministic sorted order. For user queries, `normalize_genre_filter` maps `"Other"` only when explicitly queried and returns `None` on unrecognized/noisy terms so queries return 0 matches.
* **Edition & Work Fields (Milestone 5.1+):**
  * **Literary Form (`normalize_literary_form` / `validate_literary_form`):** Stored on `works.literary_form`; maps provider/user input into the 9 canonical lowercase snake_case values (`"novel"`, `"short_stories"`, `"poetry"`, `"essay"`, `"drama"`, `"graphic_novel"`, `"biography"`, `"non_fiction"`, `"other"`) or `None`.
  * **Edition Format (`normalize_book_format` / `validate_book_format`):** Stored on `books_catalog.format`; maps provider physical formats (e.g., Open Library `physical_format`) and user input into the 5 canonical lowercase values: `"paperback"`, `"hardcover"`, `"ebook"`, `"audiobook"`, or `"other"` (ignoring `"Unknown Binding"` → `None`).
  * **Language (`normalize_language`):** Map Open Library keys (`"/languages/eng"` — rejecting malformed multi-segment slash paths), ISO 639-2 codes, and strict BCP-47 tags (`"en-US"`, `"zh-Hans-CN"`) against the real ISO 639-1 2-letter allowlist (`"en"`, `"es"`, etc.), returning `None` for invalid/unknown codes (`"und"`, `"na"`, `"xx"`, `"no-such-lang"`).
  * **Publisher (`normalize_publisher`):** Collapse whitespace and trim edges (`None` if blank).
  * **Work Keys (`normalize_work_key` & `build_work_match_key`):** Canonicalize provider work IDs (`"openlibrary:/works/..."`) and compute deterministic `(title, primary_author)` fallback fingerprints for dual-key work resolution (never matching on missing titles or empty authors, never collapsing two books with distinct non-null `external_key`s, and never allowing private manual books to enrich shared works).

## 5. Testing Policy
* **Core & CLI:** Keep pure unit tests for ISBN cleaning/checksums, normalization helpers, fallback ordering, and CLI formatting in `tests/`.
* **API Providers:** Use injected `httpx.MockTransport` clients in `tests/test_open_library.py`, `tests/test_google_books.py`, and cross-provider parity tests in `tests/test_providers.py`.