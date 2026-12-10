# Book Tracker

A fast, minimalist, open-source personal reading tracker and analytics app designed to catalog books by ISBN, cache metadata locally, and surface real insights from your reading habits.

## Project Status

**Active development** — **Milestones 0–5 completed**; **Milestone 6 (Interactive Frontend)** is in progress (**6.1 and 6.2 done**, 6.3 next) in the [development roadmap](docs/PLAN.md).

### Implemented (Milestones 0–5)

- **Local ISBN Validation & Canonicalization (`src/core/utils.py`):** Cleans formatted inputs, validates ISBN-10 and ISBN-13 checksums (modulo 10/11) locally before any database or network call, and canonicalizes ISBN-10 values to ISBN-13.
- **Cross-Provider Normalization & Works vs. Editions (`src/core/normalizers.py`, `src/core/validators.py`, `src/infrastructure/`):** Normalizes titles, author names (`"Last, First"` → `"First Last"`), sortable ISO-8601 dates, languages, publishers, work-level literary forms (`novel`, `short_stories`, `poetry`, `essay`, `drama`, `graphic_novel`, `biography`, `non_fiction`, `other`), edition formats (`paperback`, `hardcover`, `ebook`, `audiobook`, `other`), optional `page_count`/`duration_minutes`, and a compact canonical genre taxonomy; separates canonical `works` from editions (with optional ISBNs) via Dual-Key Work Resolution, merging, and work-level rankings.
- **Personal Reading Records (`src/core/validators.py`, `src/infrastructure/`):** Per-user `status` (`to_read`, `reading`, `completed`, `abandoned`), **half-star `rating` stored as `0`–`10`** (`10` = 5★, `5` = 2.5★, `NULL` = unrated; legacy 1–5 data is rescaled once by an idempotent migration), `rereads`, `notes`, and `read_date`.
- **Portable Persistence (`DATABASE_URL`):** Switches cleanly between local SQLite (`data/books.db`, default for self-hosting) and PostgreSQL (`psycopg` v3 with native `JSONB` and `NULLS LAST`) behind a shared `BookRepository` protocol (`src/infrastructure/factory.py`, `database.py`, `postgres.py`).
- **Multi-Provider Fallback Chain (`src/core/providers.py`, `src/infrastructure/`):** Resolves ISBNs strictly in order — **Local DB → Open Library → Google Books → Manual Entry** — caching results automatically.
- **Hardened FastAPI Backend (`src/api/`):** Decoupled REST API exposing `/health`, `/api/books` CRUD (including `PUT` full replace, `PATCH` partial update, ISBN lookup + manual entry fallback, combined filtering by `q`/`title`/`author`/`genre`/`status`/`min_rating`/`language`/`literary_form`/`format`, deterministic sorting with `NULL`s last, and bounded pagination), and `/api/works` (paginated works search, paginated work rankings, editions, merge, and edition re-linking) protected by env-configurable `slowapi` read/write rate limits, strict allowlist CORS (rejecting `*`), spoof-safe proxy IP handling, and baseline security headers.
- **Minimal Interactive CLI (`main.py`):** Thin terminal wrapper supporting ISBN lookup/tracking, manual entry, personal library listing, and local title search over the configured `DATABASE_URL` with clean exits (`q`, blank line, `Ctrl+C`, `Ctrl+D`).
- **Automated Verification (`tests/`, `frontend/src/test/`, `skills/`, `.github/workflows/CI.yml`):** Python unit and integration suite (`pytest` with mocked HTTP transports, `TestClient`, SQLite, and PostgreSQL SQL-contract tests), Ruff lint/format checks, an offline CLI smoke check, and frontend typecheck/ESLint/Vitest/Vite build — all run by one script (`agent_check.py`) locally and in GitHub Actions CI.

### In Progress (Milestone 6 — Interactive Frontend, `frontend/`)

Decoupled **React 19 + Vite + TypeScript + Tailwind CSS** web UI built from a **Stitch** mock-up (the app name "Leafline" in `frontend/src/config.ts` is a placeholder):

- **Done (6.1):** Frontend scaffold, Stitch design tokens, light/dark theme, typed `BookTrackerApiClient`, and frontend checks integrated into `agent_check.py` and CI.
- **Done (6.2):** Toggleable **Cover Grid** and **Sortable Table**, detail drawer (status, notes, rereads, rating, delete), **Works & Rankings** tab with lazy edition expansion, server-side sort/pagination, **half-star rating control** (0–5★ in 0.5 steps), and an editorial placeholder cover for books with missing or broken covers.
- **Next (6.3):** Reactive search bar, combined filters (`genre`, `status`, `min_rating`, `author`), and the ISBN lookup / manual-entry add-book flow. ISBN-less books are currently read-only in the UI until ID-based endpoints land.

### Planned Roadmap (Milestone 7)

- **Milestone 7 — Analytics, Auth & Deployment:** Reading analytics dashboard, Argon2 + JWT / OAuth authentication, Docker Compose self-hosting guide, and Spain/EU GDPR compliance.

## Repository Structure

```text
.
├── AGENTS.md                 # Rules and conventions for AI coding agents
├── main.py                   # Thin interactive CLI entry point
├── pyproject.toml            # Project metadata, dependencies, Ruff, and Pytest config
├── uv.lock                   # Deterministic uv lockfile
├── .env.example              # Sample environment variables (copy to .env)
├── .github/workflows/CI.yml  # GitHub Actions: runs the full verification gate on PRs and main
├── data/                     # Local SQLite database storage (ignored by Git)
├── docs/
│   ├── PLAN.md               # Phased roadmap and live milestone tracker
│   └── guides/               # Step-by-step feature implementation guides
├── frontend/                 # React + Vite + TypeScript + Tailwind web UI (Milestone 6)
├── scripts/                  # Standalone maintenance scripts (e.g., normalize_catalog.py)
├── skills/                   # Modular agent skills and verification scripts
├── src/
│   ├── api/                  # FastAPI app, schemas, security middleware, dependencies, and /api/books + /api/works routes
│   ├── core/                 # Domain models, errors, interfaces, normalizers, providers, validators, ISBN utils
│   └── infrastructure/       # Open Library & Google Books clients, DB factory, and SQLite/PostgreSQL repositories
└── tests/                    # Unit and integration test suite (pytest)
```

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