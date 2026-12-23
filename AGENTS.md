# AGENTS.md — Global Instructions for Coding Agents

This file defines the mandatory rules, conventions, and workflow for any AI coding agent collaborating on the **Book Tracker** repository. It replaces the old `context.md` rules and serves as the single source of truth for agent behavior.

---

## 1. Guiding Principles
1. **Pacing & Simplicity First (YAGNI):** Implement minimal, working, robust solutions for the active milestone in `docs/PLAN.md`. Never introduce enterprise patterns, heavy ORMs, async loops, or speculative abstractions prematurely.
2. **Explain the "Why":** Keep technical explanations concise, practical, and directly tied to the current step.
3. **Preserve User Autonomy:** Work incrementally and respect guided-learning requests (when asked for guidance rather than code, provide steps, not full implementations). Do not jump ahead to network mocks, CLI frameworks, or extra libraries unless requested or required by the active milestone.
4. **Separation of Concerns:** Keep `main.py` thin (user interaction only), pure models/validation/interfaces in `src/core/`, and external APIs or databases in `src/infrastructure/`.

---

## 2. Environment & Standard Commands (`uv`)
This project uses **`uv`** exclusively for Python dependency and virtual environment management. Always run commands from the **project root** so `src.*` imports resolve properly.

* Sync virtual environment and dependencies:
  `uv sync`
* Add a runtime or dev dependency:
  `uv add <package>` / `uv add --dev <package>`
* Run the interactive CLI:
  `uv run python main.py`
* Run the FastAPI server locally:
  `uv run uvicorn src.api.app:app --reload`
* Run the full verification gate (Python imports, Ruff lint/format, pytest, offline CLI smoke check, plus frontend typecheck, ESLint, Vitest, and Vite build):
  `uv run python skills/verify-and-build/scripts/agent_check.py`
* Run test suite or linter individually:
  `uv run python -m pytest`
  `uv run python -m ruff check .`
* Frontend (React + Vite, run from `frontend/`; use `npm.cmd` on Windows PowerShell):
  `npm ci` (install), `npm run dev` (dev server on `http://localhost:5173`), `npm run typecheck`, `npm run lint`, `npm test`, `npm run build`

---

## 3. Repository Map
```text
book-tracker/
├── AGENTS.md                   # Global rules & agent workflow (this file)
├── LICENSE                     # GNU Affero General Public License v3.0 (AGPL-3.0-or-later)
├── README.md                   # Overview, setup, and self-hosting philosophy
├── pyproject.toml              # Dependencies (fastapi, uvicorn, slowapi, pyjwt, argon2-cffi, psycopg, httpx, python-dotenv, pytest, ruff)
├── uv.lock                     # Deterministic uv lockfile
├── Dockerfile                  # Non-root Python 3.12 + uv backend container image (PORT-aware)
├── docker-compose.yml          # Self-hosting stack (web Nginx proxy + api + optional postgres profile)
├── docker-compose.ghcr.yml     # Compose override for pulling prebuilt multi-arch GHCR images
├── render.yaml                 # Render Blueprint for EU Docker FastAPI deployment
├── fly.toml                    # Fly.io manifest for EU Docker FastAPI deployment
├── .dockerignore               # Root Docker build exclusions
├── main.py                     # Thin CLI entry point
├── .env / .env.example         # Local secrets & config (USER_AGENT, DATABASE_URL, CORS/rate limits, optional OAuth/JWT & Cloud mode)
├── .aiignore / .gitignore      # Privacy & Git exclusions
├── .github/workflows/
│   ├── CI.yml                  # CI: runs agent_check.py, live PostgreSQL 16 integration tests & Docker Compose smoke checks
│   └── docker-release.yml      # Publishes multi-arch (amd64 + arm64) GHCR images + Lite Self-Host Release Pack on v* tags
├── data/                       # Local SQLite DBs & sample fixtures (DBs ignored by Git)
├── docs/
│   ├── PLAN.md                 # Phased roadmap & live progress tracker
│   ├── guides/                 # Feature & deployment guides (cli-interaction.md, self-hosting.md, cloud-deployment.md)
│   ├── design/                 # Local-only Stitch mock-ups (gitignored; never commit)
│   └── LEGAL_GDPR.md           # Spain/EU GDPR, LOPDGDD, LSSI-CE, ePrivacy, Terms & Pre-Launch checklist
├── frontend/                   # Decoupled React 19 + Vite + TypeScript + Tailwind web UI (Milestones 6–10)
│   ├── .env.example            # VITE_API_BASE_URL (backend origin or '/' for same-origin proxy)
│   ├── Dockerfile              # Multi-stage Node 22 build + unprivileged Nginx container
│   ├── nginx.conf              # Same-origin /api/ (20m body, 180s timeout) & /health reverse proxy, camera=(self) + /sw.js no-cache headers
│   ├── vercel.json             # Vercel SPA rewrites, camera=(self)/PWA CSP & /sw.js no-cache headers
│   ├── netlify.toml            # Netlify SPA fallback, camera=(self)/PWA CSP & /sw.js no-cache headers
│   ├── public/                 # PWA manifest.webmanifest, static-shell-only sw.js, favicon.svg & anti-aliased PNG icons (180/192/512/maskable)
│   ├── tailwind.config.ts      # Stitch design tokens
│   └── src/
│       ├── api/client.ts       # Typed BookTrackerApiClient (auth, GDPR export/erasure, books, shelves, quotes, CSV/JSON import/export, overrides, consensus, sessions, works, goals & analytics)
│       ├── config.ts           # API base URL resolver, app/support/source URLs & strict HTTP(S) URL sanitizer (`safeHttpUrl` / `safeCoverUrl`)
│       ├── components/         # AccountModal, AddBookModal, AnalyticsCharts, AnalyticsView, AppShell, AuthSignInView, BookCover, BookDetailDrawer, BookGrid, BookTable, FilterBar, GoalEditorModal, ImportExportModal, IsbnScannerPanel, LibraryGoalStrip, LogSessionModal, PrivacyModal, ReadingGoalSection, ShelfManagerModal, StarRating, SupportView, Toast, UpdateModal, WorksView
│       ├── hooks/              # useAnimatedPresence, useInstallPrompt (PWA), useTheme (light/dark), useUpdateChecker
│       ├── types/api.ts        # API contract types
│       ├── utils/              # barcode.ts (native BarcodeDetector + lazy @zxing), filters.ts, formatters.ts, isbn.ts, scanQueue.ts, shelves.ts
│       └── test/               # Vitest + Testing Library suites
├── scripts/                    # Standalone maintenance scripts (e.g., normalize_catalog.py, verified by agent_check.py)
├── skills/                     # Modular domain & workflow skills (mandatory where noted in Section 5)
│   ├── book-api-normalizer/SKILL.md
│   ├── codebase-auditor/SKILL.md
│   ├── git-github-sync/SKILL.md
│   ├── grill-me/SKILL.md
│   ├── security-and-db/SKILL.md
│   └── verify-and-build/
│       ├── SKILL.md
│       └── scripts/agent_check.py
├── src/
│   ├── api/
│   │   ├── app.py              # FastAPI app factory & ASGI entry point
│   │   ├── auth.py             # AuthConfig, PKCE (S256), stateless JWT cookies & CSRF Origin verification
│   │   ├── cloud.py            # CloudConfig (OFFICIAL_CLOUD_MODE quotas, supporter perks & consensus quorum)
│   │   ├── dependencies.py     # Per-request repo, provider chain, session user, admin & supporter gating
│   │   ├── schemas.py          # Pydantic request/response contracts (incl. GDPR export, CSV/JSON migration, updates & community suggestions)
│   │   ├── security.py         # Strict CORS, slowapi rate limiting, MaxBodySizeMiddleware & security headers
│   │   ├── updates.py          # Cached GitHub Releases update checker, semver comparator & optional webhook trigger
│   │   └── routes/             # /api/auth (incl. GDPR export/rectification/erasure), /api/books (incl. /sessions, /shelves, /quotes, /import/csv*, /import/json*, /export/csv, overrides & suggestions), /api/shelves, /api/works, /api/analytics, /api/goals, and /api/system routers
│   ├── core/
│   │   ├── analytics.py        # Pure Core & Advanced reading/session analytics & streak aggregations
│   │   ├── backup_restore.py   # Pure Leafline JSON backup parser, validator & idempotent deduplication helpers
│   │   ├── consensus.py        # Pure quorum-based structured metadata community consensus engine
│   │   ├── csv_migration.py    # Pure Goodreads/StoryGraph/Leafline CSV parser, formula-safe exporter & duplicate matcher
│   │   ├── errors.py           # Domain exceptions (ConfigurationError, auth/OAuth conflict & exchange errors)
│   │   ├── interfaces.py       # Abstract contracts (BookProvider, BookRepository)
│   │   ├── models.py           # Domain dataclasses (User, OAuthAccount, EditionOverride, ReadingGoal, Shelf, BookQuote, UserDataExport, Book, UserBook, Work, WorkRanking, ReadingSession, ReadingProgress)
│   │   ├── normalizers.py      # Cross-provider metadata & work-key normalizers
│   │   ├── providers.py        # Pure provider combinators (FallbackBookProvider)
│   │   ├── utils.py            # ISBN cleaning, modulo 10/11 validation & ISBN-13 conversion
│   │   └── validators.py       # Reading status, rating (0-10 half-stars), rereads, read_date, session & user/auth validators
│   └── infrastructure/
│       ├── database.py         # SQLiteBookRepository & CachedBookProvider
│       ├── factory.py          # DATABASE_URL parser & SQLite/PostgreSQL repository factory
│       ├── google_books.py     # GoogleBooksClient implementing BookProvider
│       ├── oauth.py            # OAuthClient implementing GitHub & Google OAuth 2.0 + PKCE HTTP flows
│       ├── open_library.py     # OpenLibraryClient implementing BookProvider
│       └── postgres.py         # PostgresBookRepository (psycopg v3)
└── tests/                      # Unit & integration tests (pytest)
```

---

## 4. Non-Negotiable Security & Privacy Rules
* **Zero secrets or personal info in Git:** Never hardcode personal emails, `USER_AGENT` contact strings, API keys, or tokens in tracked files. Keep real values in `.env` (gitignored and aiignored) and dummy placeholders in `.env.example`.
* **Early validation:** Validate every user-supplied ISBN locally via `src.core.utils.validate_isbn` before querying any database or external API.
* **Safe SQL:** Starting in Milestone 3, always use parameterized queries. String interpolation in SQL is strictly forbidden.
* **Self-Hosting Integrity:** Keep future official cloud quotas or donation features behind environment flags so self-hosted instances remain clean and unrestricted for personal use.

---

## 5. Agent Workflow (Per-Task & Milestone Completion)

### Per-Task Workflow
1. Read `docs/PLAN.md` (and any active guide in `docs/guides/`) to confirm the current milestone/increment.
2. Run a `skills/grill-me/SKILL.md` round at the start of each new increment to pressure-test scope, assumptions, and edge cases before writing implementation code.
3. Ensure you are on an appropriate feature branch (`feat/...`, `fix/...`, `docs/...`, `chore/...`) rather than committing directly to `main`.
4. **Mandatory security & domain skills:** You **must** load and follow `skills/security-and-db/SKILL.md`—alongside any additional security skills added under `skills/` in the future—before modifying database code, API routes/schemas/dependencies, authentication/session logic, environment/CORS/rate-limit rules, or privacy/GDPR documentation. Also load other relevant skills before touching their scope (e.g., `skills/book-api-normalizer/SKILL.md` for API adapters/normalizers, `skills/git-github-sync/SKILL.md` for Git commits/PRs).
5. Keep diffs small and well-typed (Python 3.11+ type hints).
6. **Mandatory build & verification skill:** You **must** follow `skills/verify-and-build/SKILL.md` on every coding task and run `uv run python skills/verify-and-build/scripts/agent_check.py` until it exits `0` before finishing any coding task or committing. Follow `skills/git-github-sync/SKILL.md` when committing or opening a PR.
7. Tick completed checkboxes in `docs/PLAN.md` when an increment is verified.

### Mandatory Milestone-Completion Audit
Every time a milestone in `docs/PLAN.md` is finished (before marking the milestone `(Completed)` or merging its final PR):
1. **Obligatory codebase & documentation audit:** Run a comprehensive audit using `skills/codebase-auditor/SKILL.md` across both the codebase and the rest of the documentation (`AGENTS.md`, `docs/PLAN.md`, `README.md`, `docs/guides/`, and `skills/`), verifying compliance with `skills/security-and-db/SKILL.md` and any future security skills in `skills/`.
2. **Triage & remediate:** Address `[CRITICAL]` and `[HIGH]` findings (and any user-approved `[MEDIUM]`/`[LOW]` items), and update stale documentation (`AGENTS.md`, `docs/PLAN.md`, `README.md`, guides, and skills) so docs match the codebase.
3. **Final verification gate:** Re-run `skills/verify-and-build/SKILL.md` (`uv run python skills/verify-and-build/scripts/agent_check.py`) after all audit fixes and documentation updates before closing the milestone.