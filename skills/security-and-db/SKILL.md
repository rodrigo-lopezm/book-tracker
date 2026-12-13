---
name: security-and-db
description: Mandatory relational design standards (SQLite/PostgreSQL), indexing, FTS5, FastAPI cybersecurity, and GDPR compliance for Book Tracker. Must be used alongside any future security skills whenever modifying DB, API, auth, security, or legal/GDPR files.
---

# Skill: Database, Cybersecurity, and Legal Compliance

**Mandatory:** Load and follow this skill—alongside any additional security skills added under `skills/` in the future—whenever you work on `src/infrastructure/` (database repositories), `src/api/`, authentication/sessions, environment/CORS/rate-limiting/security logic, or `docs/LEGAL_GDPR.md`.

## 1. Relational Model & Performance (Milestone 3+)
* **Strict table separation (Work vs. Edition vs. User):**
  * `users` *(Milestone 6/7 readiness)*: User accounts (`id TEXT PRIMARY KEY` UUID, `email TEXT UNIQUE`, `password_hash TEXT`, `tier TEXT NOT NULL DEFAULT 'self_hosted'` in `'free' | 'pro' | 'self_hosted'`, `created_at`).
  * `works` *(Milestone 5.1+)*: Canonical literary pieces (`id`, `external_key UNIQUE`, `match_key`, `canonical_title`, `authors`, `genres`, `first_publish_date`, `literary_form`, `created_at`) grouping editions across languages and publishers. Place `literary_form` (`novel`, `short_stories`, `poetry`, `essay`, `drama`, `graphic_novel`, `biography`, `non_fiction`, `other`, or `None`) on `works`, not on `books_catalog`.
  * `books_catalog`: Catalog editions (`id`, `isbn TEXT UNIQUE` nullable, `work_id` FK to `works.id`, `title`, `authors`, `genres`, `publish_date`, `format`, `page_count`, `duration_minutes`, `language`, `publisher`, `cover_url`, `source`, `created_by_user_id`, `created_at`).
    * Keep edition-specific attributes on `books_catalog`: `format` (`paperback`, `hardcover`, `ebook`, `audiobook`, `other`, or `None`), `page_count` (`> 0` or `None`), and `duration_minutes` (`> 0` or `None`, for audiobooks).
    * Track provenance and manual scoping with `source` (`open_library`, `google_books`, `manual`) and nullable `created_by_user_id` (`REFERENCES users(id) ON DELETE SET NULL`) so user-created manual books without an ISBN stay scoped to their creator instead of polluting the shared public catalog.
  * `user_books`: Private per-user reading records (`id`, `user_id` FK to `users.id` `ON DELETE CASCADE`, `book_id` FK to `books_catalog.id` `ON DELETE RESTRICT`, `status`, `rating`, `rereads`, `notes`, `read_date`) with `UNIQUE(user_id, book_id)`.
    * Enforce `ON DELETE RESTRICT` on `user_books.book_id` to protect personal reading history from accidental catalog cleanup.
    * Enforce `ON DELETE CASCADE` on `user_books.user_id` to guarantee clean GDPR right-to-erasure deletion when a user account is removed.
  * `reading_sessions` *(Milestone 8+)*: Private per-session reading activity (`id`, `user_book_id` FK to `user_books.id` `ON DELETE CASCADE`, `session_date` `YYYY-MM-DD`, `pages_read`, `current_page`, `duration_minutes`, `current_chapter`, `notes`, `created_at`).
    * Enforce `ON DELETE CASCADE` on `reading_sessions.user_book_id` so removing a tracked book or deleting a user account cleanly erases all associated reading sessions.
    * Scope all session reads, inserts, and deletes strictly to `user_books.user_id = current_user_id`.
* **Optional ISBNs & atomic inserts/upserts:**
  * `books_catalog.isbn` is `TEXT UNIQUE` and **nullable** (with a DB check forbidding blank strings). Never store empty strings `""` for missing ISBNs—always normalize blank inputs to `None` (`NULL`) before DB writes so SQL `UNIQUE` allows multiple ISBN-less books without constraint collisions.
  * When `isbn IS NOT NULL`, use `INSERT INTO books_catalog (...) VALUES (...) ON CONFLICT(isbn) DO NOTHING` followed by a parameterized `SELECT id`.
  * When `isbn IS NULL`, do **not** use `ON CONFLICT(isbn)`; use a standard `INSERT` (returning the new row ID, or an `external_key` upsert where applicable on `works`).
  * Use `INSERT INTO user_books (...) VALUES (...) ON CONFLICT(user_id, book_id) DO UPDATE SET ...` for atomic personal record updates.
* **Query performance:**
  * Maintain B-Tree indexes on `books_catalog.isbn` ($\mathcal{O}(\log N)$ lookups), `books_catalog.work_id`, `books_catalog.created_by_user_id`, `works.external_key`, `works.match_key`, `user_books` (`(user_id, book_id)` unique, `user_id`, `book_id`, `rating`), and `reading_sessions` (`(user_book_id, session_date DESC, id DESC)`, `session_date`).
  * Use **SQLite FTS5** for local full-text search by title (and PostgreSQL `tsvector` + GIN indexes in cloud deployments).
  * *(Milestone 5+)* Enforce **mandatory pagination** (`limit` capped e.g. `<= 100`, plus `offset`) on top-level collection list endpoints (`/api/books`, `/api/works`, `/api/works/rankings`); per-work `/api/works/{work_id}/editions` returns all editions of a single work.
* **Domain validation & SQLite schema evolution (Milestone 4+):**
  * Validate optional `isbn` (converting `""`/whitespace to `None` and canonicalizing valid ISBNs to ISBN-13), `works.literary_form` (`novel`, `short_stories`, `poetry`, `essay`, `drama`, `graphic_novel`, `biography`, `non_fiction`, `other`, or `None`), `books_catalog.format` (`paperback`, `hardcover`, `ebook`, `audiobook`, `other`, or `None`), `page_count` (`1..100,000` or `None`), `duration_minutes` (`1..1,000,000` or `None`), `source` (`open_library`, `google_books`, `manual`), `user_books` fields (`status` in `to_read`/`reading`/`completed`/`abandoned`, `rating` integer `0–10` half-star scale where `0` = 0★, `1` = 0.5★, `10` = 5.0★, and `None` = unrated, `rereads >= 0`, `read_date`), and `reading_sessions` fields (`session_date` `YYYY-MM-DD`, `pages_read` `1..100,000`, `current_page` `0..100,000`, `duration_minutes` `1..1,000,000`, bounded `current_chapter`/`notes`, and at least one detail field) in `src/core/validators.py` before every DB write so PostgreSQL 32-bit `INTEGER` bounds are never exceeded.
  * Remember `CREATE TABLE IF NOT EXISTS` does not alter an existing local `data/books.db`. Inspect `PRAGMA table_info` / `PRAGMA foreign_key_list` and run idempotent migrations safely.
  * **SQLite `NOT NULL` / FK constraint migrations:** SQLite cannot drop `NOT NULL` or modify `FOREIGN KEY`/`CHECK` constraints via `ALTER TABLE`. Dropping `NOT NULL` on an existing `books_catalog.isbn` (or updating FK actions) requires a transactional table-recreation migration (temporarily toggling `PRAGMA foreign_keys = OFF` around the transaction, recreating indexes/triggers, re-enabling `PRAGMA foreign_keys = ON`, and running `PRAGMA foreign_key_check`) **plus** `INSERT INTO books_catalog_fts(books_catalog_fts) VALUES('rebuild');` to keep the external-content FTS5 index synchronized.
* **Local vs. Cloud portability (SQLite ↔ PostgreSQL):**
  * Read `DATABASE_URL` from `.env` so the app runs on local SQLite (`data/books.db`) for personal/self-hosted use and PostgreSQL (Supabase/Neon) in production.
  * Keep SQLite and PostgreSQL schema/migrations aligned in the repository layer while accounting for key engine differences:
    * Auto-increment primary keys: SQLite `INTEGER PRIMARY KEY` vs. PostgreSQL `INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY`.
    * Timestamps & arrays: SQLite ISO `TEXT` vs. PostgreSQL `TIMESTAMPTZ` and `JSONB`.
    * Full-text search: SQLite external-content FTS5 (`books_catalog_fts`) vs. PostgreSQL `tsvector` + GIN index (`USING GIN (to_tsvector('simple', title))`).
    * Nullable ISBN migration: SQLite transactional table recreation + FTS5 rebuild vs. PostgreSQL `ALTER TABLE books_catalog ALTER COLUMN isbn DROP NOT NULL` (plus `ALTER TABLE ... ADD COLUMN IF NOT EXISTS`).

## 2. Backend Cybersecurity (Milestone 5 & 7)
* **Secrets management:** Never hardcode credentials, personal emails (`USER_AGENT`), or API keys. Keep them in `.env` (excluded in both `.gitignore` and `.aiignore`) with safe dummy values in `.env.example`.
* **Password hashing:** Use **Argon2** exclusively (`argon2-cffi` / `pwdlib`). Never use MD5, unsalted SHA-256, or plaintext storage.
* **Sessions & tokens:** Issue short-lived JWTs in cookies configured with `HttpOnly=True`, `Secure=True` (over HTTPS), and `SameSite="lax"` (or `"strict"`).
* **Anti-abuse & DoS protection:**
  * Add per-IP/per-user *rate limiting* via `slowapi` (stricter on auth and ISBN creation endpoints).
  * Enforce per-account quotas only when `OFFICIAL_CLOUD_MODE=true`.
  * Configure **CORS** with an explicit allowlist of origins (never `*` with credentials enabled).

## 3. Mandatory Legal Checklist (Spain / EU — GDPR & LOPD)
Before launching the official hosted instance publicly, document and implement in `docs/LEGAL_GDPR.md`:
1. **Cookie Consent (ePrivacy Directive):** Blocking banner with no pre-checked boxes and an equally accessible reject button if any non-essential cookies are used. (If only strictly necessary `HttpOnly` session cookies are used, state this transparently.)
2. **Privacy Policy:** Data controller identity, purpose, legal basis, server/provider locations (EU), retention period, and easy GDPR/ARCO rights (access, rectification, erasure, and data export).
3. **Terms and Conditions:** Acceptable use, indie uptime/availability disclaimer, donation/supporter policy, and non-commercial licensing restrictions.