---
name: security-and-db
description: Relational design standards (SQLite/PostgreSQL), indexing, FTS5, FastAPI cybersecurity, and GDPR compliance for Book Tracker.
---

# Skill: Database, Cybersecurity, and Legal Compliance

Use this skill whenever you work on `src/infrastructure/` (database repositories), `src/api/`, environment security, or `docs/LEGAL_GDPR.md`.

## 1. Relational Model & Performance (Milestone 3+)
* **Strict table separation:**
  * `books_catalog`: Shared global book metadata (`id`, `isbn UNIQUE NOT NULL`, `title`, `authors`, `genres`, `publish_date`, `cover_url`, `created_at`).
  * `user_books`: Private per-user reading records (`id`, `user_id`, `book_id` FK to `books_catalog.id`, `status`, `rating`, `rereads`, `notes`, `read_date`).
* **Atomic inserts:** Always use `INSERT INTO books_catalog (...) VALUES (...) ON CONFLICT(isbn) DO NOTHING` followed by a parameterized `SELECT id` (or `RETURNING id`) to prevent race conditions and duplicate rows.
* **Query performance:**
  * Maintain a B-Tree index on `isbn` ($\mathcal{O}(\log N)$ lookups) plus indexes on `user_id`, `book_id`, and `rating`.
  * Use **SQLite FTS5** for local full-text search by title.
  * *(Milestone 5+)* Enforce **mandatory pagination** (`limit` capped e.g. `<= 100`, plus `offset`) on all list endpoints.
* **Domain validation & schema evolution (Milestone 4+):** Validate `user_books.status` (`to_read`, `reading`, `completed`, `abandoned`) and rating bounds in `src/core/` / repository methods. Remember `CREATE TABLE IF NOT EXISTS` does not alter an existing local `data/books.db`, so handle new constraints or migrations safely.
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