# Book Tracker

A fast, minimalist, open-source personal reading tracker and analytics app designed to catalog books by ISBN, cache metadata locally, and surface real insights from your reading habits.

## Project Status

**All planned roadmap milestones (Milestones 0–9) completed!** See the [development roadmap](docs/PLAN.md), [Self-Hosting Guide](docs/guides/self-hosting.md), [Cloud Production Deployment Guide](docs/guides/cloud-deployment.md), and [Legal & GDPR Compliance](docs/LEGAL_GDPR.md).

### Implemented (Milestones 0–9)

- **Local ISBN Validation & Canonicalization (`src/core/utils.py`):** Cleans formatted inputs, validates ISBN-10 and ISBN-13 checksums (modulo 10/11) locally before any database or network call, and canonicalizes ISBN-10 values to ISBN-13.
- **Cross-Provider Normalization & Works vs. Editions (`src/core/normalizers.py`, `src/core/validators.py`, `src/infrastructure/`):** Normalizes titles, author names (`"Last, First"` → `"First Last"`), sortable ISO-8601 dates, languages, publishers, work-level literary forms (`novel`, `short_stories`, `poetry`, `essay`, `drama`, `graphic_novel`, `biography`, `non_fiction`, `other`), edition formats (`paperback`, `hardcover`, `ebook`, `audiobook`, `other`), optional `page_count`/`duration_minutes`, and a compact canonical genre taxonomy; separates canonical `works` from editions (with optional ISBNs) via Dual-Key Work Resolution, merging, and work-level rankings.
- **Personal Reading Records & Session Logs (`src/core/validators.py`, `src/infrastructure/`):** Per-user `status` (`to_read`, `reading`, `completed`, `abandoned`), **half-star `rating` stored as `0`–`10`** (`10` = 5★, `5` = 2.5★, `NULL` = unrated; legacy 1–5 data is rescaled once by an idempotent migration), `rereads`, `notes`, `read_date`, and granular `reading_sessions` (`session_date`, `pages_read`, `current_page`, `duration_minutes`, `current_chapter`, `notes`) with automatic `to_read` → `reading` promotion and live progress summaries.
- **Portable Persistence (`DATABASE_URL`):** Switches cleanly between local SQLite (`data/books.db`, default for self-hosting) and PostgreSQL (`psycopg` v3 with native `JSONB` and `NULLS LAST`) behind a shared `BookRepository` protocol (`src/infrastructure/factory.py`, `database.py`, `postgres.py`).
- **Multi-Provider Fallback Chain (`src/core/providers.py`, `src/infrastructure/`):** Resolves ISBNs strictly in order — **Local DB → Open Library → Google Books → Manual Entry** — caching results automatically.
- **Opt-In OAuth 2.0 Authentication, Account Linking & GDPR/ARCO Rights (`src/api/auth.py`, `src/api/routes/auth.py`, `src/infrastructure/oauth.py`, `docs/LEGAL_GDPR.md`):** Self-hosted instances run with zero login by default (`AUTH_ENABLED=false`). When enabled (`AUTH_ENABLED=true`), provides GitHub & Google OAuth 2.0 + PKCE (`S256`) login, CSRF-protected `POST` multi-provider account linking/unlinking (`user_oauth_accounts`), stateless `HttpOnly`/`Secure` JWT session cookies (`pyjwt`) with per-user `token_version` revocation (`POST /api/auth/logout-all`), Origin/Referer CSRF verification, `ADMIN_EMAILS` role sync (auto-promotion and auto-demotion on login) for catalog merges and supporter tiers, and self-service GDPR/ARCO endpoints: portable JSON export (`GET /api/auth/me/export`), profile rectification (`PATCH /api/auth/me`), and confirmed cascade erasure (`DELETE /api/auth/me`).
- **Optional Hosted Cloud Quotas, Supporter Perks & Safe Community Consensus (`src/api/cloud.py`, `src/core/consensus.py`):** Self-hosting (`OFFICIAL_CLOUD_MODE=false`) stays 100% unrestricted. In hosted cloud mode (`OFFICIAL_CLOUD_MODE=true`), full library tracking, reading sessions, progress bars, works, filters, and Core Analytics (`/api/analytics/overview`) remain completely free, while voluntary supporters unlock unlimited cloud book storage and Advanced Reading Insights (`/api/analytics/advanced`). Shared catalog edits are isolated per user in `user_book_overrides` (SQLite & PostgreSQL), with quorum-based community suggestions (`GET /api/books/records/{record_id}/community-suggestions`) restricted strictly to validated structured fields (`format`, `literary_form`, ISO `language`, canonical `genres`, and median `page_count`/`duration_minutes` — never free-text or `cover_url`).
- **Hardened FastAPI Backend (`src/api/`):** Decoupled REST API exposing `/health`, `/api/auth` (`me`, `PATCH /me`, `GET /me/export`, `DELETE /me`, `logout`, `POST /logout-all`, `{provider}/login`, `POST /{provider}/link`, `{provider}/callback`, `DELETE /providers/{provider}`, admin `PATCH /users/{user_id}/tier`), `/api/books` CRUD (including read-only `GET /api/books/lookup/{isbn}` preview returning `404` on genuine misses and `503` on upstream provider outages, uniform ID-based `GET/PUT/PATCH/DELETE /api/books/records/{record_id}`, `PATCH /api/books/records/{record_id}/edition`, `DELETE /api/books/records/{record_id}/edition-override`, `GET /api/books/records/{record_id}/community-suggestions`, `GET/POST/DELETE /api/books/records/{record_id}/sessions`, ISBN-based endpoints, ISBN-less manual creation, combined filtering, deterministic sorting with `NULL`s last, and bounded pagination), `/api/works` (user-scoped paginated works search, paginated work rankings, tracked/all editions with override parity, merge, and edition re-linking), and `/api/analytics` (`overview` and `advanced` aggregations with hybrid session/edition attribution, forgiving streaks, weekly/monthly session pace, active-book progress, optional `year` filter, and optional timezone-aligned `today` query parameter) protected by env-configurable `slowapi` read/write/lookup/auth/export rate limits, strict allowlist CORS (rejecting `*`), spoof-safe proxy IP handling, `Cache-Control: no-store` on `/api/` responses, and baseline security/CSP headers.
- **Interactive Web Frontend (`frontend/` — React 19 + Vite + TypeScript + Tailwind CSS):** Built from a **Stitch** mock-up (placeholder brand "Leafline" in `frontend/src/config.ts`) featuring light/dark themes, pinned desktop sidebar navigation, optional OAuth **Sign In** view, **Account Settings** modal (link/unlink GitHub & Google, display-name rectification, JSON export, confirmed account erasure, cloud quota display, sign out), transparent **Privacy, Cookies & Export** modal (`PrivacyModal`), toggleable **Cover Grid** and **Sortable Table** (with active-book progress bars), collapsible combined filters & debounced search, **Add Book modal**, **Log Session modal** (with **+ New book** round-trip and 100% completion prompt), inline & drawer editing (including personal overrides, 1-click community suggestions, and session history), **Works & Rankings** tab, **Reading Analytics dashboard** (with graceful voluntary supporter perk callout in cloud free tier), **0–5★ half-star rating controls**, and **100% locally bundled WOFF2 fonts & icons** (zero Google Fonts CDN requests).
- **Self-Hosting & EU Cloud Deployment (`Dockerfile`, `docker-compose.yml`, `render.yaml`, `fly.toml`, `frontend/vercel.json`, `frontend/netlify.toml`):** Two-container non-root Docker Compose stack (`web` unprivileged Nginx reverse proxy + `api` FastAPI backend) with `./data:/app/data` SQLite persistence and optional `--profile postgres` ([Self-Hosting Guide](docs/guides/self-hosting.md)), plus ready-to-use EU cloud deployment manifests for Render, Fly.io, Vercel, Netlify, and Cloudflare ([Cloud Production Deployment Guide](docs/guides/cloud-deployment.md)).
- **Minimal Interactive CLI (`main.py`):** Thin terminal wrapper supporting ISBN lookup/tracking, manual entry, personal library listing, and local title search over the configured `DATABASE_URL` with clean exits (`q`, blank line, `Ctrl+C`, `Ctrl+D`).
- **Automated Verification (`tests/`, `frontend/src/test/`, `skills/`, `.github/workflows/CI.yml`):** Python unit and integration suite (`pytest` with mocked HTTP transports, `TestClient`, SQLite, PostgreSQL SQL-contract tests, and live PostgreSQL 16 integration tests in CI), Ruff lint/format checks, an offline CLI smoke check, and frontend typecheck/ESLint/Vitest/Vite build — all run by one script (`agent_check.py`) locally and in GitHub Actions CI.

## Repository Structure

```text
.
├── AGENTS.md                 # Rules and conventions for AI coding agents
├── LICENSE                   # GNU Affero General Public License v3.0 (AGPL-3.0-or-later)
├── main.py                   # Thin interactive CLI entry point
├── pyproject.toml            # Project metadata, dependencies, Ruff, and Pytest config
├── uv.lock                   # Deterministic uv lockfile
├── Dockerfile                # Non-root Python 3.12 + uv FastAPI backend image (PORT-aware)
├── docker-compose.yml        # Self-hosting Compose stack (SQLite default + optional postgres profile)
├── render.yaml               # Render Blueprint for EU cloud backend deployment
├── fly.toml                  # Fly.io manifest for EU cloud backend deployment
├── .env.example              # Sample environment variables (copy to .env)
├── .github/workflows/CI.yml  # GitHub Actions: full verification gate, live PostgreSQL integration tests & Docker Compose smoke checks
├── data/                     # Local SQLite database storage (ignored by Git)
├── docs/
│   ├── PLAN.md               # Phased roadmap and milestone tracker
│   ├── LEGAL_GDPR.md         # Spain/EU GDPR, LOPDGDD, LSSI-CE, ePrivacy & Terms documentation
│   └── guides/               # Feature & deployment guides (cli-interaction.md, self-hosting.md, cloud-deployment.md)
├── frontend/                 # React + Vite + TypeScript + Tailwind web UI, Nginx Dockerfile, vercel.json & netlify.toml
├── scripts/                  # Standalone maintenance scripts (e.g., normalize_catalog.py)
├── skills/                   # Modular agent skills and verification scripts
├── src/
│   ├── api/                  # FastAPI app, auth/JWT/PKCE, cloud config, schemas, security middleware, dependencies, and /api/auth, /api/books, /api/works, /api/analytics routes
│   ├── core/                 # Domain models, analytics, community consensus, errors, interfaces, normalizers, providers, validators, ISBN utils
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

- **Free personal self-hosting:** Comprehensive documentation in [`docs/guides/self-hosting.md`](docs/guides/self-hosting.md) explains how to deploy and run the app privately at zero cost with zero logins or cloud quotas.
- **Supporting development:** Optional hosted cloud mode (`OFFICIAL_CLOUD_MODE=true`, documented in [`docs/guides/cloud-deployment.md`](docs/guides/cloud-deployment.md)) provides a free core tier alongside optional voluntary supporter perks intended solely to cover infrastructure costs and sustain independent development.

## License

This project is open-source software licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0-or-later)** — see [`LICENSE`](LICENSE) for the full terms.

You are free to inspect, modify, contribute to, and self-host Book Tracker. In accordance with Section 13 of the AGPLv3, if you run a modified version as a network service (including hosted/cloud instances), you must make the complete corresponding source code of your modified version available to users interacting with it over the network under the same AGPLv3 license. Third-party book metadata and covers fetched from Open Library or Google Books remain subject to those providers' respective terms.
