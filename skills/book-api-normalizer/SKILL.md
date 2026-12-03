---
name: book-api-normalizer
description: Rules and patterns for validating ISBNs, querying Open Library and Google Books via BookProvider with fallback, and normalizing authors and genres.
---

# Skill: Book API Normalizer & Fallback

Use this skill whenever you create or modify code in `src/core/` or `src/infrastructure/` related to ISBNs, book providers, or metadata normalization.

## 1. Local ISBN Validation (Before Any Network Call)
Implemented in `src/core/utils.py`:
1. `clean_isbn(raw)` strips hyphens (`-`) and whitespace.
2. `validate_isbn(raw)` verifies exact length of **10** or **13** characters and checks the mathematical checksum:
   * **ISBN-13:** Alternating weights $1$ and $3$, verifying $\sum_{i=1}^{13} w_i d_i \equiv 0 \pmod{10}$.
   * **ISBN-10:** Weights from $10$ down to $1$ (`'X'`/`'x'` = 10), verifying $\sum_{i=1}^{10} (11-i) d_i \equiv 0 \pmod{11}$.
3. Always validate before hitting the database or external APIs.
4. *(Milestone 3+)* When storing in `books_catalog`, normalize valid ISBN-10 values to **ISBN-13** (or store a canonical key) to prevent duplicates between ISBN-10 and ISBN-13 editions of the same book.

## 2. Provider Contract (`BookProvider`) & Current Open Library Adapter
* All external providers must implement `BookProvider` in `src/core/interfaces.py` and return `Optional[Book]` (from `src/core/models.py`).
* **Primary Provider (`src/infrastructure/open_library.py`):**
  * Uses `https://openlibrary.org/api/books?bibkeys=ISBN:{isbn}&format=json&jscmd=data`.
  * Enforces a non-default `USER_AGENT` loaded from `.env` (raises `ValueError` at initialization if missing).
  * Uses `httpx` with explicit timeouts and redirect following; returns `None` cleanly on invalid ISBN, `404`, or network errors while logging at `WARNING`/`ERROR`.

## 3. Fallback Chain (Milestone 4+)
Resolve in this strict order:
1. **Local Catalog (SQLite/PostgreSQL):** Look up by normalized ISBN first. Return immediately if found.
2. **Open Library (`OpenLibraryClient`):** Primary external source.
3. **Google Books (`GoogleBooksClient`):** Fallback when Open Library returns `None` or lacks essential fields (`GET https://www.googleapis.com/books/v1/volumes?q=isbn:{isbn}`).
4. **Manual Entry:** Prompt the user to supply title/authors if all providers miss.

## 4. Normalization Rules (Milestone 4+)
* **Authors:** Collapse duplicate whitespace, strip trailing punctuation, flip single-comma `"Last, First"` strings into `"First Last"`, and deduplicate preserving order.
* **Genres / Categories:** Lowercase and strip accents from Open Library subjects or Google Books BISAC paths (e.g., `"Fiction / Science Fiction / Cyberpunk"`), mapping them to a finite canonical taxonomy (e.g., *Science Fiction*, *Fantasy*, *Non-Fiction*, *Finance & Business*, *Technology*, *Classics*, *Other*). Discard noisy tags such as `"Protected DAISY"` or `"In library"`.

## 5. Testing Policy
* **Current stage (Milestones 1–2):** Pure unit tests only (ISBN cleaning/checksums and CLI formatting helpers). Defer network mocks until Milestone 4.
* **Milestone 4+:** Add mocked HTTP payload tests covering Open Library success, fallback to Google Books on `404`/timeout, and total miss behavior.