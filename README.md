# Book Tracker

A fast, minimalist, open-source personal reading tracker and analytics app designed to catalog books by ISBN, cache metadata locally, and surface real insights from your reading habits.

## Project Status

**Active development** — currently through **Milestone 3** of the [development roadmap](docs/PLAN.md).

### Implemented (Milestones 0–3)

- **Local ISBN Validation (`src/core/utils.py`):** Cleans formatted inputs and validates ISBN-10 and ISBN-13 checksums (modulo 10/11) locally before any database or network call.
- **Open Library Client (`src/infrastructure/open_library.py`):** Implements `BookProvider` to look up title, authors, publish date, and cover URLs via Open Library while enforcing a configured `USER_AGENT`.
- **Interactive CLI (`main.py`):** Minimal terminal loop supporting ISBN lookups, `"Unknown"` fallbacks for missing fields, and clean exits (`q`, blank line, `Ctrl+C`, `Ctrl+D`).
- **Local SQLite Persistence & Cache (`src/infrastructure/database.py`):** Persists catalog entries (`books_catalog`) and reading records (`user_books`) in `data/books.db`, avoids duplicate network requests via `CachedBookProvider`, and supports SQLite FTS5 title search.
- **Automated Verification (`tests/`, `skills/`):** Unit and integration tests (`pytest` with in-memory SQLite), Ruff lint/format checks, and an offline CLI smoke check.

### Planned Roadmap (Milestones 4–7)

- **Milestone 4 — Extended Tracking & Normalization:** Personal reading status (`to_read`, `reading`, `completed`, `abandoned`), ratings, rereads, notes, Google Books fallback, and author/genre normalization.
- **Milestone 5 — Backend API:** Decoupled FastAPI endpoints with combined filters, server-side pagination, rate limiting, and SQLite/PostgreSQL switching via `DATABASE_URL`.
- **Milestone 6 — Interactive Frontend:** Cover-grid and sortable-table views with reactive search and filters.
- **Milestone 7 — Analytics, Auth & Deployment:** Reading analytics dashboard, Argon2 + JWT authentication, Docker Compose self-hosting guide, and GDPR/legal compliance.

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
├── skills/                   # Modular agent skills and verification scripts
├── src/
│   ├── core/                 # Domain models, errors, interfaces, and ISBN validation
│   └── infrastructure/       # Open Library client and SQLite repository/cache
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

   Edit `.env` and replace the placeholder `USER_AGENT` with your own contact string (required by Open Library):

   ```env
   USER_AGENT="BookTracker/1.0 (your-email@example.com)"
   ```

3. **Install dependencies:**

   ```bash
   uv sync
   ```

4. **Run the interactive CLI:**

   ```bash
   uv run python main.py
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