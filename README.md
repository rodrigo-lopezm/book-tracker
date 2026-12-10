# Book Tracker

A fast, minimalist, open-source personal reading tracker and analytics app designed to catalog books by ISBN, cache metadata locally, and surface real insights from your reading habits.

## Project Status

**Active development** — **Milestones 0–4 and 5.1–5.3 completed**, continuing **Milestone 5** of the [development roadmap](docs/PLAN.md).

### Implemented (Milestones 0–5.3)

- **Local ISBN Validation & Canonicalization (`src/core/utils.py`):** Cleans formatted inputs, validates ISBN-10 and ISBN-13 checksums (modulo 10/11) locally before any database or network call, and canonicalizes ISBN-10 values to ISBN-13.
- **Cross-Provider Normalization & Works vs. Editions (`src/core/normalizers.py`, `src/core/validators.py`, `src/infrastructure/database.py`):** Normalizes titles, author names (`"Last, First"` → `"First Last"`), sortable ISO-8601 dates, languages, publishers, and a compact canonical genre taxonomy; separates canonical `works` from ISBN-specific editions with Dual-Key Work Resolution, merging, and work-level rankings.
- **Multi-Provider Fallback Chain (`src/core/providers.py`, `src/infrastructure/`):** Resolves ISBNs strictly in order — **Local SQLite → Open Library → Google Books → Manual Entry** — caching results automatically in SQLite.
- **FastAPI Backend (`src/api/`):** Decoupled REST API exposing `/health`, `/api/books` CRUD (with ISBN lookup + manual entry fallback, combined filtering by `q`/`title`/`author`/`genre`/`status`/`min_rating`/`language`, deterministic sorting with `NULL`s last, and bounded pagination), and `/api/works` (paginated works search, paginated work rankings, editions, merge, and edition re-linking) backed by per-request SQLite repositories and Pydantic validation.
- **Minimal Interactive CLI (`main.py`):** Thin terminal wrapper supporting ISBN lookup/tracking, manual entry, personal library listing, and local FTS5 title search with clean exits (`q`, blank line, `Ctrl+C`, `Ctrl+D`).
- **Automated Verification (`tests/`, `skills/`):** 335 unit and integration tests (`pytest` with mocked HTTP transports, `TestClient`, and SQLite), Ruff lint/format checks, and an offline CLI smoke check.

### Planned Roadmap (Milestones 5.4–7)

- **Milestone 5.4 — API Hardening & `DATABASE_URL` Portability:** Add rate limiting (`slowapi`), strict allowlist CORS configuration, and `DATABASE_URL` support switching cleanly between local SQLite (self-hosted) and PostgreSQL (cloud).
- **Milestone 6 — Interactive Frontend:** Build a decoupled React/Next.js web UI based on a **Stitch** design mockup with toggleable cover-grid and sortable-table views plus reactive search and filters.
- **Milestone 7 — Analytics, Auth & Deployment:** Reading analytics dashboard, Argon2 + JWT / OAuth authentication, Docker Compose self-hosting guide, and Spain/EU GDPR compliance.

## Repository Structure

```text
.
├── AGENTS.md                 # Rules and conventions for AI coding agents
├── main.py                   # Thin interactive CLI entry point
├── pyproject.toml            # Project metadata, dependencies, Ruff, and Pytest config
├── uv.lock                   # Deterministic uv lockfile
├── .env.example              # Sample environment variables (copy to .env)
├── data/                     # Local SQLite database storage (ignored by Git)
├── docs/
│   ├── PLAN.md               # Phased roadmap and live milestone tracker
│   └── guides/               # Step-by-step feature implementation guides
├── scripts/                  # Standalone maintenance scripts (e.g., normalize_catalog.py)
├── skills/                   # Modular agent skills and verification scripts
├── src/
│   ├── api/                  # FastAPI app, schemas, dependencies, and /api/books + /api/works routes
│   ├── core/                 # Domain models, errors, interfaces, normalizers, providers, validators, ISBN utils
│   └── infrastructure/       # Open Library client, Google Books client, and SQLite repository/cache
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

5. **Run tests and verification checks:**

   ```bash
   uv run pytest
   uv run ruff check .
   uv run python skills/verify-and-build/scripts/agent_check.py
   ```

## Self-Hosting & Open Source Philosophy

This project is built in the open so any reader can self-host their own library on a personal computer, Raspberry Pi, or home server (NAS/Docker) with complete ownership of their data.

- **Free personal self-hosting:** Comprehensive documentation will explain how to deploy and get the most out of the app privately at zero cost.
- **Supporting development:** An official hosted instance will provide a free tier alongside optional freemium perks or donations intended solely to cover infrastructure costs and sustain independent development.

## License & Commercial Use

*(Final license text pending in `LICENSE` — e.g., a license restricting third-party commercial SaaS exploitation.)*

The source code is publicly available for inspection, learning, contributions, and personal non-commercial self-hosting. Copying, modifying, or hosting this software to operate a commercial multi-user service or resell it as a third-party product is not permitted without explicit written authorization from the author.