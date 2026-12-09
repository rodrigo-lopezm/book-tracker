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
* Run the full verification gate (imports, Ruff, pytest, offline CLI smoke check):
  `uv run python skills/verify-and-build/scripts/agent_check.py`
* Run test suite or linter individually:
  `uv run pytest`
  `uv run ruff check .`

---

## 3. Repository Map
```text
book-tracker/
├── AGENTS.md                   # Global rules & agent workflow (this file)
├── README.md                   # Overview, setup, and self-hosting philosophy
├── pyproject.toml              # Dependencies (fastapi, uvicorn, httpx, python-dotenv, pytest, ruff)
├── uv.lock                     # Deterministic uv lockfile
├── main.py                     # Thin CLI entry point
├── .env / .env.example         # Local secrets (USER_AGENT, future DB/API keys)
├── .aiignore / .gitignore      # Privacy & Git exclusions
├── data/                       # Local SQLite DBs & sample fixtures (DBs ignored by Git)
├── docs/
│   ├── PLAN.md                 # Phased roadmap & live progress tracker
│   ├── guides/                 # Step-by-step feature guides (e.g., cli-interaction.md)
│   └── LEGAL_GDPR.md           # Future legal/licensing checklist
├── scripts/                    # Standalone maintenance or seeding scripts (e.g., normalize_catalog.py)
├── skills/                     # Modular domain & workflow skills loaded on demand
│   ├── book-api-normalizer/SKILL.md
│   ├── grill-me/SKILL.md
│   ├── security-and-db/SKILL.md
│   ├── verify-and-build/
│   │   ├── SKILL.md
│   │   └── scripts/agent_check.py
│   └── git-github-sync/SKILL.md
├── src/
│   ├── api/
│   │   ├── app.py              # FastAPI app factory & ASGI entry point
│   │   ├── dependencies.py     # Per-request repo, provider chain & user scoping
│   │   ├── schemas.py          # Pydantic request/response contracts
│   │   └── routes/             # /api/books and /api/works routers
│   ├── core/
│   │   ├── errors.py           # Domain exceptions (e.g., ConfigurationError)
│   │   ├── interfaces.py       # Abstract contracts (e.g., BookProvider)
│   │   ├── models.py           # Domain dataclasses (Book, UserBook, Work, WorkRanking)
│   │   ├── normalizers.py      # Cross-provider metadata & work-key normalizers
│   │   ├── providers.py        # Pure provider combinators (FallbackBookProvider)
│   │   ├── utils.py            # ISBN cleaning, modulo 10/11 validation & ISBN-13 conversion
│   │   └── validators.py       # Reading status, rating, rereads & read_date validators
│   └── infrastructure/
│       ├── database.py         # SQLiteBookRepository & CachedBookProvider
│       ├── google_books.py     # GoogleBooksClient implementing BookProvider
│       └── open_library.py     # OpenLibraryClient implementing BookProvider
└── tests/                      # Unit & integration tests (pytest)
```

---

## 4. Non-Negotiable Security & Privacy Rules
* **Zero secrets or personal info in Git:** Never hardcode personal emails, `USER_AGENT` contact strings, API keys, or tokens in tracked files. Keep real values in `.env` (gitignored and aiignored) and dummy placeholders in `.env.example`.
* **Early validation:** Validate every user-supplied ISBN locally via `src.core.utils.validate_isbn` before querying any database or external API.
* **Safe SQL:** Starting in Milestone 3, always use parameterized queries. String interpolation in SQL is strictly forbidden.
* **Self-Hosting Integrity:** Keep future official cloud quotas or donation features behind environment flags so self-hosted instances remain clean and unrestricted for personal use.

---

## 5. Per-Task Agent Workflow
1. Read `docs/PLAN.md` (and any active guide in `docs/guides/`) to confirm the current milestone/increment.
2. Run a `skills/grill-me/SKILL.md` round at the start of each new increment to pressure-test scope, assumptions, and edge cases before writing implementation code.
3. Ensure you are on an appropriate feature branch (`feat/...`, `fix/...`, `docs/...`, `chore/...`) rather than committing directly to `main`.
4. Load the relevant `SKILL.md` in `skills/` before modifying API adapters, database code, security logic, or Git commits.
5. Keep diffs small and well-typed (Python 3.11+ type hints).
6. Run `uv run python skills/verify-and-build/scripts/agent_check.py` before finishing any coding task, and follow `skills/git-github-sync/SKILL.md` when committing or opening a PR.
7. Tick completed checkboxes in `docs/PLAN.md` when an increment is verified.