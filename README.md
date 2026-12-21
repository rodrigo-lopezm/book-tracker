# Book Tracker (Leafline)

A fast, minimalist, open-source **self-hosted reading tracker and analytics app** designed to catalog books by ISBN, cache metadata locally, log reading sessions, and surface real insights from your reading habits—with **zero logins, zero trackers, and 100% local ownership of your data by default**.

[![License: AGPL v3](https://img.shields.io/badge/License-AGPLv3-blue.svg)](LICENSE)

---

## Why Self-Host Book Tracker?

- **Private & Local-First by Default:** Runs out of the box with `AUTH_ENABLED=false` and SQLite (`data/books.db`). Your library never leaves your laptop, Raspberry Pi, or home server/NAS.
- **Offline-Ready UI (Zero Font CDNs):** All typography and Material Symbols icons are bundled locally via `@fontsource/*`—zero requests to Google Fonts, zero analytics scripts, zero tracking cookies.
- **Unrestricted Forever:** Every feature—library tracking, works & editions, reading sessions, progress bars, full reading analytics, and portable JSON backups—is completely unlocked for self-hosters.

---

## Features at a Glance

- **Smart ISBN Lookup & Multi-Provider Fallback:** Locally validates ISBN-10 / ISBN-13 checksums (modulo 10/11 + GS1 `978`/`979` Bookland prefix) before querying **Local Catalog → Open Library → Google Books → Manual Entry**, distinguishing genuine `404` misses from temporary `503` upstream outages.
- **Works vs. Editions Modeling:** Separates canonical literary `works` from individual ISBN editions (paperback, hardcover, ebook, audiobook, language, publisher, page count/duration, cover URL) with cross-provider metadata normalization and work-level rankings.
- **Editorial Web UI (React 19 + Tailwind CSS):** Daylight & Nightstand (dark) themes, toggleable **Cover Grid** and **Sortable Table** views, debounced search (title, author, ISBN), combined filters, **0–5★ half-star ratings**, inline editing, and a clean clothbound fallback cover placeholder.
- **Reading Sessions & Granular Progress:** Log daily reading sessions (`pages_read`, `current_page`, `duration_minutes`, `current_chapter`, notes) with auto-calculated deltas, active-book progress bars, **"+ New book"** round-trip inside the session logger, and one-click completion prompts at 100%.
- **Reading Analytics & Streaks Dashboard:** KPIs, shelf & half-star rating distributions, distinct-work top authors & genres, forgiving live reading streaks, rolling 12-week & monthly session pace (Pages / Time toggles), format/language/literary-form breakdowns, and per-year filtering.
- **Zero-Lock-In Migration & Full Backups:** Auto-detected **Goodreads / StoryGraph / Leafline CSV bulk import** with live preview, duplicate handling, batched ISBN metadata enrichment, and formula-safe Goodreads-superset **CSV export**, plus full **Leafline JSON backup export & idempotent restore** (preserving books, reading sessions, notes, ratings, and per-user edition overrides).
- **Mobile Barcode Capture, Installable PWA & Toggleable Updates:** On-device browser **ISBN barcode scanner** (`BarcodeDetector` with lazy-loaded `@zxing/browser` fallback), plain-HTTP LAN barcode photo fallback, a persistent **bulk-scan review queue** with dismissible banner, **installable PWA support** (web app manifest, custom Leafline icons, static-shell-only service worker with one-click reload on app updates), and a **toggleable "Update available" notification** with one-click Docker command copy or optional Watchtower/Portainer webhook updates (`UPDATE_WEBHOOK_URL`).
- **Portable Persistence:** Local SQLite with WAL mode and FTS5 title search out of the box, or optional PostgreSQL (`DATABASE_URL` + `psycopg` v3 with `JSONB` & GIN search).
- **Interactive CLI (`main.py`):** Thin terminal interface for quick ISBN lookup, manual entry, library listing, and FTS5 title search.

---

## Quick Start: Self-Host with Docker Compose (Recommended)

**Requirements:** Docker Engine + Docker Compose v2 (`docker compose`). Full NAS, reverse-proxy, backup, and PostgreSQL instructions live in the **[Self-Hosting Guide](docs/guides/self-hosting.md)**.

1. **Clone the repository, prepare `./data`, and copy `.env.example`:**

   ```bash
   git clone https://github.com/rodrigo-lopezm/book-tracker.git
   cd book-tracker
   mkdir -p data
   cp .env.example .env
   ```

2. **Set your `USER_AGENT` in `.env`** *(requested by Open Library; optional `GOOGLE_BOOKS_API_KEY` enables Google Books fallback)*:

   ```env
   USER_AGENT="BookTracker/1.0 (your-email@example.com)"
   # GOOGLE_BOOKS_API_KEY="your-google-books-api-key"
   ```

3. **Build and launch the stack:**

   ```bash
   docker compose up -d --build
   ```

   Open **`http://localhost:8080`** in your browser! (Change `BOOK_TRACKER_PORT` in `.env` if port `8080` is already in use.)

> **Zero-Clone Release Pack (Multi-Arch `amd64` + `arm64` / Raspberry Pi):** On every tagged GitHub Release (`v*.*.*`), download the standalone **`docker-compose.yml`** + **`.env.example`** assets directly from the Release page (no `git clone` or local build required), or grab the bare-metal lite `.zip`. From a cloned repo you can also pull GHCR images with:
> ```bash
> docker compose -f docker-compose.yml -f docker-compose.ghcr.yml pull
> docker compose -f docker-compose.yml -f docker-compose.ghcr.yml up -d --no-build
> ```

---

## Local / Bare-Metal Development

**Requirements:** Python 3.11+, [`uv`](https://docs.astral.sh/uv/), and Node.js 22 LTS (for the web UI).

```bash
# 1. Configure .env and install Python dependencies
cp .env.example .env
uv sync

# 2. Run the FastAPI backend (http://localhost:8000) or interactive CLI
uv run uvicorn src.api.app:app --reload
# or: uv run python main.py

# 3. Run the React web UI (http://localhost:5173)
cd frontend
npm ci
npm run dev
```

Run the full verification gate (Python imports, Ruff lint/format, `pytest`, offline CLI smoke test, TypeScript typecheck, ESLint, Vitest, and Vite production build):

```bash
uv run python skills/verify-and-build/scripts/agent_check.py
```

---

## Optional / Advanced Modes

Self-hosting requires none of the following—they remain completely dormant unless explicitly enabled via `.env`:

- **PostgreSQL Backend (Local or External Cloud DB):** Set `DATABASE_URL="postgresql://..."` to connect to either the optional Docker Compose database (`docker compose --profile postgres up -d --build`) **or an external managed PostgreSQL database** (Neon, Supabase, Aiven, or a remote VPS)—see [Self-Hosting Guide](docs/guides/self-hosting.md#5-switching-to-postgresql---profile-postgres).
- **Optional Multi-User LAN Passwords or OAuth 2.0 (`AUTH_ENABLED=true`):** Choose **no login** (default), **local Argon2id username/password accounts** (`LOCAL_AUTH_ENABLED=true`, first user auto-admin, `ALLOW_REGISTRATION` household lock—ideal for shared offline LANs), **GitHub/Google OAuth 2.0 + PKCE (`S256`)**, or both side-by-side—complete with CSRF-protected `POST` account linking, stateless `HttpOnly` JWT sessions, **"Sign out all devices"** (`token_version`), and self-service JSON export/erasure (see [Self-Hosting Guide](docs/guides/self-hosting.md#7-optional-multi-user-authentication-auth_enabled)).
- **Optional Hosted Cloud Mode (`OFFICIAL_CLOUD_MODE=true`):** Per-user edition overrides (`user_book_overrides`), quorum-based structured community suggestions, optional cloud quotas, EU free-tier deployment manifests (`render.yaml`, `fly.toml`, `vercel.json`, `netlify.toml`), and Spain/EU GDPR documentation (see [Cloud Production Deployment Guide](docs/guides/cloud-deployment.md) and [Legal & GDPR Compliance](docs/LEGAL_GDPR.md)).

---

## Roadmap (Post-`v1.1.0`)

Future releases focus on reading personalization, lightweight opt-in sharing, and low-resource flexibility—while keeping self-hosting **100% free forever**, with **zero ads, zero tracking, and zero affiliate links**:

- **`v1.2.0` — Personalization & Goals:** Annual reading goals, custom shelves/tags, lending tracker & quotes, cover picker / local cover upload, and voluntary Supporter badge + curated editorial reading themes.
- **`v1.3.0` — Smart Shelf, 80/20 Sharing & Toggles:** Local-first "What to Read Next" picker (with optional BYOK / local Ollama), downloadable "Year in Books" share cards, optional read-only public shelves & private household/book-club views (no public social feed/moderation trap), and lightweight feature toggles for low-resource setups.
- **`v2.0.0` (If Traction Justifies It):** Managed EU Cloud hosting, Calibre/KOReader importers, and an open-source native mobile barcode-scanner companion app.

See [`docs/PLAN.md`](docs/PLAN.md) for the complete milestone breakdown.

---

## Repository Structure

```text
.
├── AGENTS.md                        # Rules and conventions for AI coding agents
├── LICENSE                          # GNU Affero General Public License v3.0 (AGPL-3.0-or-later)
├── main.py                          # Thin interactive CLI entry point
├── pyproject.toml                   # Project metadata, dependencies, Ruff, and Pytest config
├── uv.lock                          # Deterministic uv lockfile
├── Dockerfile                       # Non-root Python 3.12 + uv FastAPI backend image (PORT-aware)
├── docker-compose.yml               # Self-hosting Compose stack (SQLite default + optional postgres profile)
├── docker-compose.ghcr.yml          # Compose override for prebuilt multi-arch GHCR images
├── render.yaml                      # Optional Render Blueprint for EU cloud backend deployment
├── fly.toml                         # Optional Fly.io manifest for EU cloud backend deployment
├── .env.example                     # Sample environment variables (copy to .env)
├── .github/workflows/               # CI (agent_check.py, live PostgreSQL 16 & Docker smoke) + GHCR Docker releases
├── data/                            # Local SQLite database storage (ignored by Git)
├── docs/
│   ├── PLAN.md                      # Phased roadmap and milestone tracker (v1.1.0 complete + post-v1.1.0 roadmap)
│   ├── LEGAL_GDPR.md                # Spain/EU GDPR, LOPDGDD, LSSI-CE & ePrivacy documentation
│   └── guides/                      # Self-hosting, cloud deployment & historical milestone guides
├── frontend/                        # React 19 + Vite + TypeScript + Tailwind PWA web UI & Nginx container
├── scripts/                         # Standalone maintenance scripts (e.g., normalize_catalog.py)
├── skills/                          # Modular agent skills and automated verification gate
├── src/
│   ├── api/                         # FastAPI app, auth/JWT/PKCE, cloud config, schemas, security middleware & routes
│   ├── core/                        # Domain models, analytics, CSV/JSON migration, community consensus, normalizers, providers, validators & ISBN utils
│   └── infrastructure/              # Open Library, Google Books & OAuth clients, DB factory & SQLite/PostgreSQL repositories
└── tests/                           # Python unit and integration test suite (pytest)
```

---

## Support

If `book-tracker` helped you organize your personal library, feel free to support ongoing open-source development:

<a href="https://github.com/sponsors/rodrigo-lopezm" target="_blank"><img src="https://img.shields.io/badge/Sponsor-GitHub%20Sponsors-ea4aaa?style=for-the-badge&logo=githubsponsors&logoColor=white" height="40" alt="GitHub Sponsors" /></a>
<a href="https://www.buymeacoffee.com/rlopez" target="_blank"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" height="40" alt="Buy Me A Coffee" /></a>

---

## License

This project is open-source software licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0-or-later)** — see [`LICENSE`](LICENSE) for the full terms.

You are free to inspect, modify, contribute to, and self-host Book Tracker. In accordance with Section 13 of the AGPLv3, if you run a modified version as a network service (including hosted/cloud instances), you must make the complete corresponding source code of your modified version available to users interacting with it over the network under the same AGPLv3 license. Third-party book metadata and covers fetched from Open Library or Google Books remain subject to those providers' respective terms.
