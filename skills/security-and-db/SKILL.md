---
name: security-and-db
description: Mandatory relational design standards (SQLite/PostgreSQL), indexing, FTS5, FastAPI cybersecurity, and GDPR compliance for Book Tracker. Must be used alongside any future security skills whenever modifying DB, API, auth, security, or legal/GDPR files.
---

# Skill: Database, Cybersecurity, and Legal Compliance

**Mandatory:** Load and follow this skill—alongside any additional security skills added under `skills/` in the future—whenever you work on `src/infrastructure/` (database repositories), `src/api/`, authentication/sessions, environment/CORS/rate-limiting/security logic, or `docs/LEGAL_GDPR.md`.

## 1. Relational Model & Performance (Milestone 3+)
* **Strict table separation:**
  * `works` *(Milestone 5.1+)*: Canonical literary pieces (`id`, `external_key UNIQUE`, `match_key`, `canonical_title`, `authors`, `genres`, `first_publish_date`, `created_at`) grouping editions across languages and publishers.
  * `books_catalog`: Shared global ISBN editions (`id`, `isbn UNIQUE NOT NULL`, `work_id` FK to `works.id`, `title`, `authors`, `genres`, `publish_date`, `literary_form`, `format`, `language`, `publisher`, `cover_url`, `created_at`).
  * `user_books`: Private per-user reading records (`id`, `user_id`, `book_id` FK to `books_catalog.id`, `status`, `rating`, `rereads`, `notes`, `read_date`) with `UNIQUE(user_id, book_id)`.
* **Atomic inserts & upserts:**
  * Use `INSERT INTO books_catalog (...) VALUES (...) ON CONFLICT(isbn) DO NOTHING` followed by a parameterized `SELECT id`.
  * Use `INSERT INTO user_books (...) VALUES (...) ON CONFLICT(user_id, book_id) DO UPDATE SET ...` for atomic personal record updates.
* **Query performance:**
  * Maintain B-Tree indexes on `books_catalog.isbn` ($\mathcal{O}(\log N)$ lookups), `books_catalog.work_id`, `works.external_key`, `works.match_key`, and `user_books` (`(user_id, book_id)` unique, `user_id`, `book_id`, `rating`).
  * Use **SQLite FTS5** for local full-text search by title.
  * *(Milestone 5+)* Enforce **mandatory pagination** (`limit` capped e.g. `<= 100`, plus `offset`) on top-level collection list endpoints (`/api/books`, `/api/works`, `/api/works/rankings`); per-work `/api/works/{work_id}/editions` returns all editions of a single work.
* **Domain validation & schema evolution (Milestone 4+):** Validate `user_books.status` (`to_read`, `reading`, `completed`, `abandoned`), `rating` (1–5 or `None`), `rereads` (`>= 0`), `read_date`, and `books_catalog.format` (`Paperback`, `Hardcover`, `E-book`, `Audiobook`, `Other`, or `None`) in `src/core/validators.py` before every DB write. Remember `CREATE TABLE IF NOT EXISTS` does not alter an existing local `data/books.db`, so inspect `PRAGMA table_info` / use `CREATE UNIQUE INDEX IF NOT EXISTS` and additive `ALTER TABLE` migrations safely (and `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` in PostgreSQL).
* **Local vs. Cloud portability (Milestone 5+):** Read `DATABASE_URL` from `.env` so the app runs on local SQLite (`data/books.db`) for personal/self-hosted use and PostgreSQL (Supabase/Neon) in production.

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