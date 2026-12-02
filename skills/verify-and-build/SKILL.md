---
name: verify-and-build
description: Implements new Book Tracker features cleanly with uv and runs automated verification (imports, Ruff, pytest, offline CLI smoke check) before completing any coding task. Use whenever writing, refactoring, or debugging code in book-tracker.
---

# Verify and Build Workflow for `book-tracker`

Follow these steps whenever modifying code in this repository:

## 1. Environment & Dependency Check
- Ensure dependencies are synced with `uv sync`.
- If a new library is required (e.g., `fastapi`, `aiosqlite`, `argon2-cffi`), install it using `uv add <package>` (or `uv add --dev <tool>` for development tools).

## 2. Implementation Standards
- Keep `main.py` thin (terminal/UI interaction only).
- Place pure domain models, contracts, and validation under `src/core/`.
- Place external API clients and database repositories under `src/infrastructure/` (and FastAPI routes under `src/api/` from Milestone 5 onward).
- Keep functions small, deterministic, type-hinted, and unit-testable.
- Write corresponding tests under `tests/test_<module>.py`.

## 3. Mandatory Verification Gate
Run the bundled verification script using `uv` before concluding any coding task:

```bash
uv run python skills/verify-and-build/scripts/agent_check.py
```

If any check fails:
1. Read the exact traceback, lint error, or assertion failure.
2. Fix the root cause in `main.py`, `src/`, or `tests/`.
3. Re-run `agent_check.py` until it exits with status `0`.