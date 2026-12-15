# Book Tracker

A fast, minimalist, open-source personal reading tracker and analytics app designed to catalog books by ISBN, cache metadata locally, and surface real insights from your reading habits.

## Project Status

**Active development** — **Milestones 0–8 & 9.1 completed**; **Milestone 9.2 (Cloud Quotas, Supporter Perks & Safe Community Consensus)** is next in the [development roadmap](docs/PLAN.md).

### Implemented (Milestones 0–9.1)

- **Local ISBN Validation & Canonicalization (`src/core/utils.py`):** Cleans formatted inputs, validates ISBN-10 and ISBN-13 checksums (modulo 10/11) locally before any database or network call, and canonicalizes ISBN-10 values to ISBN-13.
- **Cross-Provider Normalization & Works vs. Editions (`src/core/normalizers.py`, `src/core/validators.py`, `src/infrastructure/`):** Normalizes titles, author names (`"Last, First"` → `"First Last"`), sortable ISO-8601 dates, languages, publishers, work-level literary forms (`novel`, `short_stories`, `poetry`, `essay`, `drama`, `graphic_novel`, `biography`, `non_fiction`, `other`), edition formats (`paperback`, `hardcover`, `ebook`, `audiobook`, `other`), optional `page_count`/`duration_minutes`, and a compact canonical genre taxonomy; separates canonical `works` from editions (with optional ISBNs) via Dual-Key Work Resolution, merging, and work-level rankings.
- **Personal Reading Records & Session Logs (`src/core/validators.py`, `src/infrastructure/`):** Per-user `status` (`to_read`, `reading`, `completed`, `abandoned`), **half-star `rating` stored as `0`–`10`** (`10` = 5★, `5` = 2.5★, `NULL` = unrated; legacy 1–5 data is rescaled once by an idempotent migration), `rereads`, `notes`, `read_date`, and granular `reading_sessions` (`session_date`, `pages_read`, `current_page`, `duration_minutes`, `current_chapter`, `notes`) with automatic `to_read` → `reading` promotion and live progress summaries.
- **Portable Persistence (`DATABASE_URL`):** Switches cleanly between local SQLite (`data/books.db`, default for self-hosting) and PostgreSQL (`psycopg` v3 with native `JSONB` and `NULLS LAST`) behind a shared `BookRepository` protocol (`src/infrastructure/factory.py`, `database.py`, `postgres.py`).
- **Multi-Provider Fallback Chain (`src/core/providers.py`, `src/infrastructure/`):** Resolves ISBNs strictly in order — **Local DB → Open Library → Google Books → Manual Entry** — caching results automatically.
- **Opt-In OAuth 2.0 Authentication & Account Linking (`src/api/auth.py`, `src/api/routes/auth.py`, `src/infrastructure/oauth.py`):** Self-hosted instances run with zero login by default (`AUTH_ENABLED=false`). When enabled (`AUTH_ENABLED=true`), provides GitHub & Google OAuth 2.0 + PKCE (`S256`) login, explicit multi-provider account linking/unlinking (`user_oauth_accounts`), stateless `HttpOnly`/`Secure`/`SameSite=Lax` JWT session cookies (`pyjwt`), Origin/Referer CSRF verification, and `ADMIN_EMAILS` role gating for catalog merges (`POST /api/works/merge`, `PUT /api/books/{isbn}/work`).
- **Hardened FastAPI Backend (`src/api/`):** Decoupled REST API exposing `/health`, `/api/auth` (`me`, `logout`, `{provider}/login`, `{provider}/link`, `{provider}/callback`, `DELETE /providers/{provider}`), `/api/books` CRUD (including read-only `GET /api/books/lookup/{isbn}` preview, uniform ID-based `GET/PUT/PATCH/DELETE /api/books/records/{record_id}`, `PATCH /api/books/records/{record_id}/edition`, `GET/POST/DELETE /api/books/records/{record_id}/sessions`, ISBN-based endpoints, ISBN-less manual creation, `PUT` full replace, `PATCH` partial update, combined filtering by `q` [title, author, and ISBN]/`title`/`author`/`genre`/`status`/`min_rating`/`language`/`literary_form`/`format`, deterministic sorting with `NULL`s last, and bounded pagination), `/api/works` (user-scoped paginated works search, paginated work rankings, tracked/all editions, merge, and edition re-linking), and `/api/analytics` (`overview` and `advanced` aggregations with hybrid session/edition page & audio attribution, forgiving reading streaks, weekly/monthly session pace, active-book progress, and optional `year` filter) protected by env-configurable `slowapi` read/write/lookup/auth rate limits, strict allowlist CORS (rejecting `*`), spoof-safe proxy IP handling, and baseline security headers.
- **Interactive Web Frontend (`frontend/` — React 19 + Vite + TypeScript + Tailwind CSS):** Built from a **Stitch** mock-up (placeholder brand "Leafline" in `frontend/src/config.ts`) featuring light/dark themes, pinned desktop sidebar navigation, optional OAuth **Sign In** view & **Account Settings** modal (link/unlink GitHub & Google, sign out), toggleable **Cover Grid** and **Sortable Table** (with active-book progress bars), collapsible combined filters & debounced search, **Add Book modal** (client-side ISBN validation → preview → fallback cover URL → 404 manual drop-in), **Log Session modal** (searchable book picker with **+ New book** round-trip, auto-derived `pages_read`, and one-click completion at 100%), inline & drawer editing/deletion (including edition attributes, `cover_url`, and chronological session history), **Works & Rankings** tab showing tracked editions, **Reading Analytics dashboard** (Core KPIs, status/rating/genre/author/format/language charts, forgiving streaks, Weekly/Monthly & Pages/Time session pace, Currently Reading progress cards, monthly & yearly pace, reread highlights, and partial-date callouts), **0–5★ half-star rating controls**, and **100% locally bundled WOFF2 fonts & icons** (zero Google Fonts CDN requests).
- **Docker Compose Self-Hosting (`Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`):** Two-container non-root stack (`web` unprivileged Nginx reverse proxy + `api` FastAPI backend) with `./data:/app/data` SQLite persistence by default and an optional `--profile postgres` PostgreSQL 16 profile (see [Self-Hosting Guide](docs/guides/self-hosting.md)).
- **Minimal Interactive CLI (`main.py`):** Thin terminal wrapper supporting ISBN lookup/tracking, manual entry, personal library listing, and local title search over the configured `DATABASE_URL` with clean exits (`q`, blank line, `Ctrl+C`, `Ctrl+D`).
- **Automated Verification (`tests/`, `frontend/src/test/`, `skills/`, `.github/workflows/CI.yml`):** Python unit and integration suite (`pytest` with mocked HTTP transports, `TestClient`, SQLite, and PostgreSQL SQL-contract tests), Ruff lint/format checks, an offline CLI smoke check, and frontend typecheck/ESLint/Vitest/Vite build — all run by one script (`agent_check.py`) locally and in GitHub Actions CI.

### Planned Roadmap (Remaining Milestone 9)

- **Milestone 9.2–9.4 — Hosted Cloud Launch:** `OFFICIAL_CLOUD_MODE` quotas/supporter perks & safe community consensus suggestions, Spain/EU GDPR & legal compliance (`docs/LEGAL_GDPR.md` + data export/erasure endpoints), and production deployment.

## Repository Structure

```text
.
├── AGENTS.md                 # Rules and conventions for AI coding agents
├── main.py                   # Thin interactive CLI entry point
├── pyproject.toml            # Project metadata, dependencies, Ruff, and Pytest config
├── uv.lock                   # Deterministic uv lockfile
├── Dockerfile                # Non-root Python 3.12 + uv FastAPI backend image
├── docker-compose.yml        # Self-hosting Compose stack (SQLite default + optional postgres profile)
├── .env.example              # Sample environment variables (copy to .env)
├── .github/workflows/CI.yml  # GitHub Actions: runs the full verification gate on PRs and main
├── data/                     # Local SQLite database storage (ignored by Git)
├── docs/
│   ├── PLAN.md               # Phased roadmap and live milestone tracker
│   └── guides/               # Feature & deployment guides (incl. self-hosting.md)
├── frontend/                 # React + Vite + TypeScript + Tailwind web UI + Nginx Dockerfile
├── scripts/                  # Standalone maintenance scripts (e.g., normalize_catalog.py)
├── skills/                   # Modular agent skills and verification scripts
├── src/
│   ├── api/                  # FastAPI app, auth/JWT/PKCE, schemas, security middleware, dependencies, and /api/auth, /api/books, /api/works, /api/analytics routes
│   ├── core/                 # Domain models, analytics, errors, interfaces, normalizers, providers, validators, ISBN utils
│   └── infrastructure/       # Open Library, Google Books & OAuth clients, DB factory, and SQLite/PostgreSQL repositories
└── tests/                    # Unit and integration test suite (pytest)
```

## Support

If `book-tracker` helped you organize your library or keep track of your reading list, feel free to support the project:

<a href="https://github.com/sponsors/rodrigo-lopezm" target="_blank"><img src="https://img.shields.io/badge/Sponsor-GitHub%20Sponsors-ea4aaa?style=for-the-badge&logo=githubsponsors&logoColor=white" height="40" alt="GitHub Sponsors" /></a>
<a href="https://www.buymeacoffee.com/rlopez" target="_blank"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" height="40" alt="Buy Me A Coffee" /></a>

## Quick Start (Local Development)

**Requirements:** Python 3.11+ and [`uv`](https://docs.astral.sh/uv/).

1. **Clone the repository:**

   ```bash
   git clone https://github.com/rodrigo-lopezm/book-tracker.git
   cd book-tracker
   ```

2. **Configure environment variables:**

   ```bash
   cp .env.example .env
   ```

   Edit `.env` and replace the placeholder `USER_AGENT` with your own contact string (required by Open Library), and set `GOOGLE_BOOKS_API_KEY` if you want Google Books fallback lookups:

   ```env
   USER_AGENT="BookTracker/1.0 (your-email@example.com)"
   GOOGLE_BOOKS_API_KEY="your-google-books-api-key"
   ```

3. **Install dependencies:**

   ```bash
   uv sync
   ```

4. **Run the interactive CLI or FastAPI server:**

   ```bash
   uv run python main.py
   uv run uvicorn src.api.app:app --reload
   ```

5. **Run the web UI (requires Node.js 22 LTS):** with the API running on port 8000, start the Vite dev server (it is on the default CORS allowlist at `http://localhost:5173`; set `CORS_ALLOWED_ORIGINS` in `.env` if you use another origin, and `VITE_API_BASE_URL` in `frontend/.env` if the API is not on `http://localhost:8000`):

   ```bash
   cd frontend
   npm ci
   npm run dev
   ```

6. **Run tests and verification checks:**

   ```bash
   uv run python -m pytest
   uv run python -m ruff check .
   uv run python skills/verify-and-build/scripts/agent_check.py   # full gate: Python + frontend
   ```

## Self-Hosting & Open Source Philosophy

This project is built in the open so any reader can self-host their own library on a personal computer, Raspberry Pi, or home server (NAS/Docker) with complete ownership of their data.

- **Free personal self-hosting:** Comprehensive documentation will explain how to deploy and get the most out of the app privately at zero cost.
- **Supporting development:** An official hosted instance will provide a free tier alongside optional freemium perks or donations intended solely to cover infrastructure costs and sustain independent development.

## License & Commercial Use

*(Final license text pending in `LICENSE` — e.g., a license restricting third-party commercial SaaS exploitation.)*

The source code is publicly available for inspection, learning, contributions, and personal non-commercial self-hosting. Copying, modifying, or hosting this software to operate a commercial multi-user service or resell it as a third-party product is not permitted without explicit written authorization from the author.
