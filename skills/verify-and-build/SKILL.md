---
name: verify-and-build
description: Mandatory skill for implementing Book Tracker features cleanly with uv/npm and running automated verification (Python imports, Ruff, pytest, offline CLI smoke check, plus frontend typecheck, ESLint, Vitest, and Vite build) before completing any coding task.
---

# Verify and Build Workflow for `book-tracker`

**Mandatory:** Follow these steps on every coding, refactoring, or debugging task in this repository:

## 1. Environment & Dependency Check
- Ensure Python dependencies are synced with `uv sync`.
- If a new Python library is required (e.g., `fastapi`, `slowapi`, `argon2-cffi`), install it using `uv add <package>` (or `uv add --dev <tool>` for development tools).
- When working in `frontend/`, ensure Node.js LTS dependencies are installed via `npm ci` (or `npm install` when updating `package.json`).

## 2. Implementation Standards
- Keep `main.py` thin (terminal/UI interaction only).
- Place pure domain models, contracts, and validation under `src/core/`.
- Place external API clients and database repositories under `src/infrastructure/` and FastAPI routes under `src/api/`.
- Place decoupled web UI code, typed API client, and Vitest tests under `frontend/src/`.
- Keep functions small, deterministic, type-hinted, and unit-testable.
- Write corresponding Python tests under `tests/test_<module>.py` and frontend tests under `frontend/src/test/`.

## 3. Mandatory Verification Gate
Run the bundled verification script using `uv` before concluding any coding task (it verifies Python imports including `scripts/normalize_catalog.py`, Ruff lint/format, `pytest`, offline CLI smoke check, plus `frontend/` TypeScript typecheck, ESLint, Vitest, and Vite build):

```bash
uv run python skills/verify-and-build/scripts/agent_check.py
```

If any check fails:
1. Read the exact traceback, lint error, or assertion failure.
2. Fix the root cause in `main.py`, `src/`, `tests/`, or `frontend/`.
3. Re-run `agent_check.py` until it exits with status `0`.