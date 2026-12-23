# Development Plan (Technical Roadmap) — Book Tracker

This document merges the original milestones from `context.md` with the long-term roadmap. Work strictly one milestone at a time following **Pacing & Simplicity First**.

> **Mandatory Workflow Gates (see `AGENTS.md`):**
> - Every coding task **must** follow `skills/verify-and-build/SKILL.md` (and `skills/security-and-db/SKILL.md` alongside any future security skills in `skills/` whenever touching database, API, auth, or security code).
> - Every time a milestone is finished, an audit of both the codebase and the rest of the documentation (`AGENTS.md`, `docs/PLAN.md`, `README.md`, `docs/guides/`, `skills/`) **must** be executed using `skills/codebase-auditor/SKILL.md` before marking the milestone `(Completed)`.

---

## Milestone 0: Project & Agentic Setup (Completed)
- [x] Initialize environment with `uv`, `pyproject.toml`, and `uv.lock`.
- [x] Configure `.gitignore`, `.aiignore`, `.env`, and `.env.example` (including `USER_AGENT`).
- [x] Consolidate `context.md` into `AGENTS.md` + `docs/PLAN.md` and move `guide-cli-interactions.md` into `docs/guides/cli-interaction.md`.

---

## Milestone 1: Core Domain & Open Library Client (Completed)
- [x] **ISBN Utilities (`src/core/utils.py`):** `clean_isbn`, `_validate_isbn10`, `_validate_isbn13`, and `validate_isbn`.
- [x] **Domain Models & Contracts (`src/core/models.py`, `src/core/interfaces.py`):** `Book` dataclass and `BookProvider` interface.
- [x] **Open Library Client (`src/infrastructure/open_library.py`):** Implements `BookProvider` via Open Library's ISBN and author endpoints, enforcing `USER_AGENT` from `.env` and handling HTTP/network errors gracefully.
- [x] **Core Unit Tests (`tests/`):** Pure tests for ISBN cleaning and checksum validation in `tests/test_utils.py`; provider tests in `tests/test_open_library.py`.

---

## Milestone 2: Interactive CLI (`add-cli-interaction` — Completed)
*Detailed walkthrough: [`docs/guides/cli-interaction.md`](guides/cli-interaction.md)*
- [x] **Step 1:** Build the interactive `input()` loop skeleton in `main.py` with clean exit (`q`, empty line, `Ctrl+C`, `Ctrl+D`) and `WARNING` logging.
- [x] **Step 2:** Wire `OpenLibraryClient` startup (`try/except ConfigurationError` for `USER_AGENT`), local `validate_isbn`, and `get_by_isbn` lookup into the loop.
- [x] **Step 3:** Add a pure formatting helper to display title, authors, and publish date (with `"Unknown"` fallbacks), add a pure unit test in `tests/`, and verify with tests and CLI smoke checks.

**Acceptance Criteria:** [x] Running `uv run python main.py` handles valid, hyphenated, invalid, and unknown ISBNs cleanly without tracebacks.

---

## Milestone 3: Local Relational Persistence (SQLite MVP — Completed)
**Goal:** Persist fetched books locally to avoid redundant network calls and begin tracking personal reading records.
- [x] Create `src/infrastructure/database.py` storing the database in `data/books.db` (ignored by Git) and add a cached `BookProvider`.
- [x] Implement the documented tables:
  - `books_catalog` (`id`, `isbn` `UNIQUE`, `title`, `authors`, `publish_date`, `genres`, `cover_url`, `created_at`).
  - `user_books` (`id`, `user_id`, `book_id` FK, `status`, `rating`, `rereads`, `notes`, `read_date`).
- [x] Use atomic catalog inserts (`INSERT ... ON CONFLICT(isbn)`) so cached ISBN lookups avoid Open Library requests.
- [x] Add the unique B-Tree index on `isbn`, supporting indexes for user records, and **SQLite FTS5** title search.
- [x] Add integration tests using in-memory SQLite (`:memory:`).

---

## Milestone 4: Extended Tracking, Fallback & Data Normalization (Completed)
**Goal:** Add personal reading metadata, improve catalog coverage, and standardize inconsistent API data across small, verifiable increments.
- [x] **4.1 — Pure Normalization & Domain Rules (`src/core/`):** Normalize author names (`"Last, First"` -> `"First Last"`, whitespace cleanup, deduplication), map BISAC/subject tags to a clean canonical genre list, define allowed reading statuses (`to_read`, `reading`, `completed`, `abandoned`) and rating validation, and decide on ISBN-10 -> ISBN-13 canonicalization with pure unit tests.
- [x] **4.2 — Google Books Provider (`src/infrastructure/google_books.py`):** Implement `GoogleBooksClient(BookProvider)` with local ISBN validation, optional `GOOGLE_BOOKS_API_KEY` support, author/genre normalization, and mocked HTTP tests (`httpx.MockTransport`).
- [x] **4.3 — Provider Fallback Chain & Manual Entry (`src/core/`, `src/infrastructure/`, `main.py`):** Wire `Local DB -> Open Library -> Google Books -> Manual Entry`, prompting for manual book metadata only when all providers miss, with fallback-order unit tests.
- [x] **4.4 — Personal Reading Records in DB & CLI (`src/infrastructure/database.py`, `main.py`):** Extend `SQLiteBookRepository` and the CLI flow to save, update, and list `user_books` (status, rating, rereads, notes, `read_date`) plus local title search, with integration and CLI tests.

---

## Milestone 5: Decoupled Backend API (FastAPI — Completed)
**Goal:** Model works vs. editions cleanly and expose a paginated, filterable, and secured REST API across small, verifiable increments.
- [x] **5.1 — Works vs. Editions Modeling (`src/core/`, `src/infrastructure/`):** Separate the canonical literary piece (`works`, e.g., *1984* regardless of language or publisher) from ISBN-specific editions (capturing language, publisher/editorial, and edition-specific cover) across domain models, API clients, and SQLite so rankings and reading history aggregate at the work level while preserving exact ISBN edition details.
- [x] **5.2 — Core FastAPI CRUD Endpoints (`src/api/`):** Create the FastAPI application, Pydantic request/response schemas, dependency wiring, and `GET/POST/PUT/PATCH/DELETE /api/books` endpoints backed by the repository and fallback provider chain, with `TestClient` tests.
- [x] **5.3 — Combined Filtering, Sorting & Pagination (`src/infrastructure/`, `src/api/`):** Add combined filters (`title`, `author`, `genre`, `status`, `min_rating`, plus `q`, `language`, `literary_form`, and `format`), deterministic sorting, and mandatory server-side pagination (`limit`, `offset`) with total counts and integration tests.
- [x] **5.4 — API Hardening & `DATABASE_URL` Portability (`src/api/`, `src/infrastructure/`):** Add rate limiting (`slowapi`), strict allowlist CORS configuration, baseline security headers, and `DATABASE_URL` support switching cleanly between local SQLite (self-hosted) and PostgreSQL (`psycopg` v3).

---

## Milestone 6: Interactive Frontend & Views (Completed)
**Goal:** Build a visual library interface on top of the API based on a **Stitch** design mockup.
- [x] **6.1 — Stitch Mockup & Frontend Foundation:** Design the UI in **Stitch**, scaffold the decoupled web frontend (React + Vite + TypeScript + Tailwind CSS in `frontend/`), wire typed API client calls against the FastAPI backend, and integrate frontend verification into `agent_check.py` and CI.
- [x] **6.2 — Library Views (Cover Grid & Sortable Table):** Implement toggleable **Cover Grid (YouTube-thumbnail style)** and **Sortable Table View**, edition/work detail views, and in-place reading status/rating updates. Delivered: detail drawer (status, notes, rereads, rating, delete), Works & Rankings tab with lazy edition expansion, server-side sort/pagination, **0–10 half-star ratings** (`10` = 5★, `NULL` = unrated; DB/API/CLI/UI + idempotent legacy 1–5 migration), and an editorial `BookCover` placeholder for missing/broken/1×1 covers.
- [x] **6.3 — Reactive Search, Combined Filters & Add-Book Flow:** Add reactive search bar, combined filter controls (`genre`, `status`, `min_rating` on the 0–10 scale with half-star steps, `author`, `format`, `literary_form`), and ISBN lookup / manual-entry UI flow. Delivered: ID-based `/api/books/records/{record_id}` endpoints and ISBN-less manual book creation (removing the read-only lock), read-only `GET /api/books/lookup/{isbn}` preview with strict write-tier rate limiting, ISBN search matching in `q`, debounced search & combined filter bar, `AddBookModal` with ISBN preview, fallback `cover_url`, and 404 drop-in manual flow, plus Milestone 6 completion audit remediations (multi-user visibility scoping on works/editions/rankings, 4-digit ASCII ISBN search threshold, HTTP 201/200 tracking meta, and docs sync).
  - Deferred (post-6.3): cover supply/refresh for books without covers.

---

## Milestone 7: Reading Analytics & Self-Hosting Polish (Completed)
**Goal:** Deliver a full work- and edition-level reading analytics dashboard (with a clean Core vs. Advanced contract ready for future cloud tiering) and polish the self-hosted experience.
- [x] **7.1 — Analytics Backend Aggregations (`src/core/analytics.py`, `src/infrastructure/`, `src/api/routes/analytics.py`):** Implement `GET /api/analytics/overview` (Core KPIs, status breakdown, `0–10` half-star rating distribution, distinct-work top authors & genres) and `GET /api/analytics/advanced` (monthly/yearly reading pace with partial/undated `read_date` callouts, format/literary-form/language breakdowns, reread highlights, and genre rating insights), with optional `year` filtering and full SQLite/PostgreSQL parity. Both endpoints remain unrestricted for self-hosted instances.
- [x] **7.2 — Analytics Dashboard UI (`frontend/`):** Add an **Analytics** tab in `AppShell` with an `All Time` / per-year selector and lightweight zero-dependency SVG + Tailwind chart components styled with Stitch light/dark tokens.
- [x] **7.3 — Self-Hosting Setup & Offline Polish:** Self-host frontend fonts/icons locally via `@fontsource/*` (eliminating Google Fonts CDN requests for offline LAN self-hosting and EU privacy), configure same-origin Nginx reverse-proxying (`VITE_API_BASE_URL=/`), and publish `Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml` (SQLite default + optional `postgres` profile), and [`docs/guides/self-hosting.md`](guides/self-hosting.md).

---

## Milestone 8: Reading Sessions & Granular Pace (Completed)
**Goal:** Track individual reading sessions so active ("Currently Reading") books, daily/weekly/monthly pace, and reading streaks are captured accurately without cluttering the quick log.
- [x] **8.1 — Reading Sessions Log (DB, API & Web UI):** Add a `reading_sessions` table (`id`, `user_book_id` FK with `ON DELETE CASCADE`, `session_date`, `pages_read`, `current_page`, `duration_minutes`, `current_chapter`, `notes`, `created_at` + indexes) across SQLite and PostgreSQL, expose `GET/POST/DELETE /api/books/records/{record_id}/sessions` with automatic `to_read` → `reading` promotion and single-query `progress` summaries on `UserBookResponse`, and deliver a top-bar **"+ Log Session"** `LogSessionModal` (searchable book picker with **"+ New book"** round-trip via `AddBookModal`, format-aware fields, auto-derived `pages_read` with manual override, and a one-click completion prompt at 100%), active-book progress bars + quick **"+ Session"** shortcuts in `BookGrid`/`BookTable`, and chronological session history with delete in `BookDetailDrawer`.
- [x] **8.2 — Session-Based Pace & Streak Analytics:** Extend `GET /api/analytics/overview` and `GET /api/analytics/advanced` with hybrid session/edition attribution (session `pages_read` & audiobook `duration_minutes` attributed to `session_date` without double-counting completed edition totals, falling back cleanly for session-less completed books), unioned year availability, forgiving live reading streaks (`current_streak_days` + `read_today` cue, `longest_streak_days`, `active_reading_days`, daily session pace), rolling 12-week & monthly session pace charts with Weekly/Monthly & Pages/Time toggles, Currently Reading live progress cards, sticky desktop sidebar navigation in `AppShell`, and Milestone 8 completion audit remediations (year-filtered `format_breakdown` parity and 32-bit PostgreSQL integer upper-bound guards in `src/core/validators.py`).

---

## Milestone 9: Hosted Cloud Launch (Auth, Premium Tiers, GDPR & Deployment — Completed)
**Goal:** Publish the official hosted instance safely and sustainably while keeping self-hosted instances clean and unrestricted.
- [x] **9.1 — User Authentication & Sessions:** Implemented opt-in **OAuth 2.0 + PKCE (`S256`)** for **GitHub & Google** with **explicit multi-provider account linking** (`user_oauth_accounts`, `users.role`, and `users.display_name` across SQLite and PostgreSQL with `ON DELETE CASCADE`, anti-takeover `email_exists` protection, and last-method unlink guard), stateless `HS256` JWT sessions in `HttpOnly`/`Secure`/`SameSite=Lax` cookies (`pyjwt`), Origin/Referer CSRF verification on state-changing requests, write-tier rate limiting on OAuth flows, `ADMIN_EMAILS` role promotion + admin gating on `POST /api/works/merge` and `PUT /api/books/{isbn}/work`, and frontend `AuthSignInView` + `AccountModal` (Link/Unlink/Sign Out). Self-hosted mode (`AUTH_ENABLED=false`) continues running cleanly with zero login required.
- [x] **9.2 — Cloud Quotas, Supporter Perks & Safe Community Consensus:** Kept full library tracking, reading sessions, progress bars, works, filters, and Core Analytics (`/api/analytics/overview`) completely free for all users. Added environment-driven `CloudConfig` active only when `OFFICIAL_CLOUD_MODE=true` (requiring `AUTH_ENABLED=true`): free cloud library cap (`CLOUD_FREE_MAX_BOOKS`), voluntary supporter gating on `/api/analytics/advanced` (`SUPPORTER_EMAILS` + admin `PATCH /api/auth/users/{user_id}/tier`), per-user edition overrides (`user_book_overrides` across SQLite and PostgreSQL with `DELETE /api/books/records/{record_id}/edition-override`), and quorum-based structured community suggestions (`src/core/consensus.py`, `GET /api/books/records/{record_id}/community-suggestions`) strictly for `format`, `literary_form`, canonical `genres`, ISO `language`, and median `page_count`/`duration_minutes` (never free-text or `cover_url`), plus graceful frontend supporter & community-suggestion UI while keeping self-hosted mode completely unrestricted.
- [x] **9.3 — Legal & GDPR Compliance (`docs/LEGAL_GDPR.md`):** Authored Spain/EU GDPR, LOPDGDD, LSSI-CE, ePrivacy, and Terms/Supporter documentation in [`docs/LEGAL_GDPR.md`](LEGAL_GDPR.md) with zero hardcoded personal details, implemented self-service GDPR/ARCO endpoints across SQLite and PostgreSQL (`GET /api/auth/me/export` portable JSON archive with write-tier rate limiting and `Cache-Control: no-store`, `PATCH /api/auth/me` display-name rectification, and `DELETE /api/auth/me` confirmed cascade erasure removing private manual books & orphaned works), and added transparent `PrivacyModal` + ARCO self-service controls in `AccountModal`, `AuthSignInView`, and `AppShell`.
- [x] **9.4 — Cloud Production Deployment & Milestone 9 Completion Audit:** Made `Dockerfile` port-aware (`${PORT:-8000}`), forwarded optional auth/cloud variables in `docker-compose.yml`, added `COOKIE_SAMESITE` validation (forbidding `none` without `COOKIE_SECURE=true` and `strict` when OAuth is enabled), added EU-first free-tier deployment manifests (`render.yaml`, `fly.toml`, `frontend/vercel.json`, `frontend/netlify.toml`), published [`docs/guides/cloud-deployment.md`](guides/cloud-deployment.md), and remediated Milestone 9 completion audit findings (`user_book_overrides` parity in `get_work_editions`, `401` session-expiry handling in `AnalyticsView`/`WorksView`, PostgreSQL SQL-contract tests for cloud/GDPR methods, and full documentation sync).
- [x] **9.5 — v1.0.0 Self-Hosting Launch Prep:** Switched project license to verbatim **GNU AGPLv3** (`LICENSE`), distinguished temporary upstream `503` provider outages from `404` misses, hardened OAuth account linking (`POST /api/auth/{provider}/link` + `ADMIN_EMAILS` auto-demotion + `users.token_version` "Sign out all devices"), added local LAN username/email + password auth (`LOCAL_AUTH_ENABLED=true`, Argon2id with OWASP `scrypt` fallback, automatic first-user `admin`, `ALLOW_REGISTRATION` household lock), added the zero-external-image **Support** tab and Leafline SVG favicon, and automated multi-arch (`amd64`/`arm64`) GHCR builds plus the zero-clone **Lite Self-Host Release Pack** in `.github/workflows/docker-release.yml`.

---

## Milestone 10 (`v1.1.0`): Library Migration, Restore & Mobile Capture (Completed)
**Goal:** Eliminate switching friction from Goodreads/StoryGraph and make cataloging physical bookshelves effortless from a phone browser.
- [x] **10.1 — Goodreads / StoryGraph CSV Bulk Import & CSV Export:** Guided CSV upload with preview, auto-detected Goodreads/StoryGraph/Leafline/generic column mapping, duplicate detection with optional non-destructive updates, batched rate-limit-friendly ISBN metadata enrichment (with Cloud Mode isolation/overrides and graceful quota caps), manual fallback for ISBN-less rows, and formula-safe Goodreads-superset CSV library export (`GET /api/books/export/csv`, `POST /api/books/import/csv/preview`, `POST /api/books/import/csv`, `POST /api/books/import/csv/enrich`).
- [x] **10.2 — Full JSON Backup Restore:** Import/restore a previously exported Leafline JSON archive (books, sessions, notes, ratings, and overrides) with non-destructive merge by default, optional duplicate updates, chronological idempotent session deduplication via transactional bulk inserts (`add_reading_sessions_bulk`), Cloud Mode isolation/quotas, and a **Restore JSON** tab in `ImportExportModal` (`POST /api/books/import/json/preview`, `POST /api/books/import/json`).
- [x] **10.3 — Browser ISBN Barcode Scanner:** Lightweight on-device camera barcode scanner directly inside `AddBookModal` using native `BarcodeDetector` with lazy-loaded `@zxing/browser` fallback, clear `HTTPS` / `localhost` guidance + photo-capture fallback for plain-HTTP LAN deployments, and a persistent **bulk-scan queue** with a dismissible Library reminder banner (cleared automatically on sign-out/erasure).
- [x] **10.4 — Installable PWA Support, Toggleable Updates, UI Declutter & Milestone 10 Completion Audit:** Web app manifest (`manifest.webmanifest`), anti-aliased PNG icons generated from the Leafline bookmark SVG (`180x180`, `192x192`, `512x512`, maskable `512x512`), minimal static-shell-only service worker (`sw.js` keeping `/api/` and `/health` strictly network-only with offline-safe `Response.error()` fallback and `SKIP_WAITING` one-click reload), production `Permissions-Policy`/`CSP`/`no-cache`/body-size headers across Nginx/Vercel/Netlify, subtle opt-in **"Install app"** prompt + cleaner `AppShell` sidebar/top bar, toggleable **"Update available"** notifications (`GET/POST /api/system/updates*`, `UpdateModal` switch + `UPDATE_CHECK_ENABLED` server toggle + optional admin-gated `UPDATE_WEBHOOK_URL` for Watchtower/Portainer one-click updates), and Milestone 10 completion audit remediations (multi-edition same-work duplicate matching & authorless ISBN-less dedup, React 19 `setState` bulk-scan closure fix, pre-auth `MaxBodySizeMiddleware` + Nginx `20m`/`180s`, ReDoS & null-byte/field-cap hardening, transactional bulk session restore, `enrich_csv_books` resilience, and full documentation sync).

---

## Post-`v1.1.0` Roadmap (Planned Future Releases)

> **Guiding Principles & Explicit Non-Goals:**
> - **100% Free Self-Hosted Core Forever:** No paywalled features, no "SSO/auth tax", no ads, no tracking/telemetry scripts.
> - **No Affiliate Links:** Skipped permanently to keep the UI clean and preserve self-hoster trust.
> - **80/20 Sharing Over Public Social Media:** Focus on lightweight, zero-moderation sharing (Reading Wrapped cards, opt-in read-only shelves, private household/book-club views) instead of public social feeds, comments, or DMs.
> - **Already Supported Today:** Self-hosters can already host their database on an external cloud PostgreSQL provider (Neon, Supabase, Aiven, or a remote VPS) by setting `DATABASE_URL="postgresql://..."` in `.env` (see [`docs/guides/self-hosting.md`](guides/self-hosting.md)).

### Milestone 11 (`v1.2.0`): Personalization, Goals & Voluntary Supporter Perks (In Progress)
**Goal:** Deepen everyday reading delight and introduce goodwill-based cosmetic supporter perks without locking core functionality.
- [x] **11.1 — Annual Reading Goals:** Implemented optional per-year book count (deduplicated completed works), page count, and listening-time targets (`reading_goals` table across SQLite `user_version = 4` and PostgreSQL with `ON DELETE CASCADE`), pure `compute_goal_progress` pace engine matching Analytics exactly, unrestricted `GET/PUT/DELETE /api/goals*` endpoints (100% free in both Self-Hosted and Cloud Mode), GDPR export & JSON Backup Restore integration, Analytics `ReadingGoalSection` + `GoalEditorModal`, and conditional current-year `LibraryGoalStrip`.
- [x] **11.2 — Custom Shelves/Tags, Lending & Favorite Quotes:** Implemented normalized `user_shelves`, `user_book_shelves`, and `book_quotes` tables plus `user_books.lent_to`/`lent_date` columns across SQLite (`user_version = 5` with idempotent v4→v5 migration) and PostgreSQL (`ON DELETE CASCADE`, zero-N+1 JSON shelf aggregation), unrestricted `/api/shelves*`, `/api/books/records/{id}/shelves`, `/api/books/records/{id}/quotes*`, and `?shelf=`/`?lent=` filters (100% free in both Self-Hosted and Cloud Mode), GDPR export & backward-compatible JSON Backup Restore support, and frontend `ShelfManagerModal`, `FilterBar` shelf/lent filters, `BookGrid`/`BookTable` badges, and `BookDetailDrawer` shelves, lending + Mark returned, and quotes panels.
- [ ] **11.3 — Cover Picker & Local Cover Upload:** Alternate-edition cover refresh and optional local image upload for rare/regional editions without covers (resolving the post-6.3 deferred item).
- [ ] **11.4 — Voluntary Supporter Badge & Curated Reading Themes:** Immich-style voluntary supporter recognition (subtle badge + curated editorial color themes such as *Sepia Parchment*, *Forest Study*, and *AMOLED Pitch Black*) with zero DRM or feature crippling.

### Milestone 12 (`v1.3.0`): Local-First Recommendations, 80/20 Sharing & Modular Toggles (Planned)
**Goal:** Help readers choose their next book, celebrate yearly reading milestones safely, and let minimalists/low-power servers disable optional modules.
- [ ] **12.1 — Optional Recommended Next Reads:** Local-first *"What to read next"* picker over your own `Up Next` shelf (by mood/length/format/top-rated authors) + Open Library related-work lookups, plus optional disabled-by-default BYOK / local Ollama AI recommendations ($0 server cost).
- [ ] **12.2 — 80/20 Reading Sharing (Zero Moderation Burden):** Opt-in downloadable **"Year in Books / Reading Wrapped"** PNG share cards, optional read-only public shelf links, and opt-in **private Household / Book-Club shared activity** on multi-user instances (no public comments, DMs, or algorithmic feeds).
- [ ] **12.3 — Lightweight Feature Toggles:** Clean environment and UI preference toggles to disable/hide optional or heavier modules (e.g., recommendations, analytics, works, or background enrichment) for minimalist or ultra-low-resource setups.

### Milestone 13 (`v2.0.0` — Contingent on Traction): Managed EU Cloud & Ecosystem (Planned)
**Goal:** Expand into managed convenience hosting and dedicated companion tooling only if community adoption justifies the operational overhead.
- [ ] **13.1 — Official Managed EU Cloud Launch:** Launch optional paid convenience hosting (`OFFICIAL_CLOUD_MODE=true`) under a personal domain with full EU/Spain GDPR & LSSI-CE compliance ([`docs/LEGAL_GDPR.md`](LEGAL_GDPR.md)), keeping self-hosting 100% free and feature-complete.
- [ ] **13.2 — E-Reader & Calibre Ecosystem Importers:** Calibre CSV/metadata import and optional KOReader reading-session sync.
- [ ] **13.3 — Open-Source Native Mobile Companion App:** Optional iOS/Android companion app (AGPLv3) with instant offline camera barcode scanning and quick session logging synced to any self-hosted Leafline server.
