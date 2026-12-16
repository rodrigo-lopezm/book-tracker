---
name: codebase-auditor
description: Performs a comprehensive top-to-bottom audit of the Book Tracker codebase and documentation to uncover security vulnerabilities, logic bugs, edge cases, unexpected behavioral regressions, architectural inconsistencies, and technical debt—evaluating past decisions against the future roadmap (docs/PLAN.md). Mandatory every time a milestone is finished, and also whenever the user asks for an audit, security review, architecture critique, or deep health check.
---
# Skill: Full-Stack & Architectural Codebase Auditor

This skill is **mandatory every time a milestone in `docs/PLAN.md` is finished** (before marking the milestone completed), and should also be used whenever the user asks to audit, stress-test, review, or question the design and implementation of **Book Tracker** from top to bottom.

---

## 1. Auditor Persona & Rules of Engagement

* **Constructive Skepticism:** Do not assume existing code or prior architectural decisions are optimal just because tests pass. Question assumptions, data contracts, and edge cases objectively.
* **Read-Only by Default:** Never silently rewrite the codebase during an audit. Produce a structured, prioritized diagnostic report first, and ask the user which findings they want to act on.
* **Roadmap-Aware (Without Over-Engineering):** Evaluate current code against the full architecture and roadmap in `docs/PLAN.md` (decoupled React/Vite frontend, opt-in OAuth 2.0 + PKCE multi-user auth, reading sessions & analytics, `OFFICIAL_CLOUD_MODE` quotas/overrides/consensus, Spain/EU GDPR/ARCO, and self-hosting/cloud deployment), flagging design choices that create operational risk or painful rewrites—while still respecting **Pacing & Simplicity First**.
* **Evidence-Based Findings:** Every issue must cite exact file paths, function names, or line ranges, and explain *how* it can fail in practice.

---

## 2. Five-Pillar Audit Protocol

Inspect the repository systematically across all five dimensions:

### Pillar 1: Security, Privacy & Secrets Hygiene

* **Security Skill Compliance:** Verify strict adherence to `skills/security-and-db/SKILL.md` alongside any additional security skills added under `skills/` in the future.
* **Secret Leakage:** Scan tracked files, logs, tests, and error messages for hardcoded emails (`USER_AGENT`), API keys, tokens, or local paths. Verify `.env`, `data/*.db`, and caches are excluded in both `.gitignore` and `.aiignore`.
* **Input Validation & Injection:** Verify that untrusted user inputs (ISBNs, CLI strings, API query parameters, payloads) are strictly validated (`validate_isbn`, `src/core/validators.py`, Pydantic schemas) before hitting network clients or databases. Flag any string interpolation in SQL or shell commands.
* **Network & External API Safety:** Check `httpx` clients (`src/infrastructure/`) and FastAPI endpoints (`src/api/`) for missing timeouts, unbounded redirects, missing `User-Agent` enforcement, permissive CORS, missing rate limits/security headers, or raw exception/stack-trace leaks to end users.
* **Multi-Tenant Isolation, Auth & GDPR Readiness:** Check whether shared catalog data (`works`, `books_catalog`) is strictly isolated from private user data (`users`, `user_oauth_accounts`, `user_books`, `reading_sessions`, `user_book_overrides`, and private ISBN-less manual books) so multi-user OAuth 2.0 + PKCE sessions, `OFFICIAL_CLOUD_MODE` overrides/consensus, and GDPR export/rectification/erasure (`GET/PATCH/DELETE /api/auth/me*`) preserve strict cross-tenant isolation and cascade integrity.

### Pillar 2: Logic Bugs, Edge Cases & Silent Failures

* **ISBN & Normalization Edge Cases:** Audit `clean_isbn`, `validate_isbn` (`src/core/utils.py`), and `src/core/normalizers.py` against tricky inputs: lowercase `'x'`, unicode whitespace, non-ASCII digits, leading/trailing garbage, empty strings, and ISBN-10 vs. ISBN-13 equivalence.
* **Error Masking & Ambiguous `None` Returns:** Check if network timeouts, HTTP `429` rate limits, malformed JSON payloads, and genuine `404 Not Found` responses are collapsed into an indistinguishable `None`, hiding operational failures or breaking fallback chains (`Local DB -> Open Library -> Google Books`).
* **CLI & API Resilience:** Verify `main.py` and `src/api/` handle `KeyboardInterrupt`, `EOFError`, empty inputs, unexpected API field types, and invalid payloads cleanly without tracebacks or unhandled 500s.

### Pillar 3: Unexpected Behavioral Regressions & Documentation Drift

* **Contract & Documentation Drift:** Compare actual behavior in `main.py`, `src/`, `frontend/`, `scripts/`, deployment manifests (`Dockerfile`, `docker-compose.yml`, `render.yaml`, `fly.toml`, `frontend/nginx.conf`, `vercel.json`, `netlify.toml`), and `tests/` against `AGENTS.md`, `docs/PLAN.md`, `README.md`, `docs/LEGAL_GDPR.md`, `docs/guides/`, and `skills/`. Flag undocumented behavior changes, missing entries in the `AGENTS.md` repository map, mismatched CLI/API contracts, or stale documentation.
* **Test Blind Spots:** Inspect `tests/` for missing edge-case coverage, brittle assertions, accidental live network calls during `pytest`, or functions that appear tested on the surface but skip failure branches.
* **Environment & Tooling Consistency:** Verify `pyproject.toml`, `uv.lock`, Ruff rules, and `skills/verify-and-build/scripts/agent_check.py` remain aligned with actual imports and module paths.

### Pillar 4: Architectural Consistency & Questioning Past Decisions

* **Boundary Violations:** Ensure `main.py` stays thin (no HTTP/parsing/DB logic), `src/core/` has zero dependencies on `src/infrastructure/`, `src/api/`, or external I/O libraries, and `BookProvider` / `BookRepository` interfaces accurately reflect what callers need.
* **Data Model Critique (`src/core/models.py`):** Challenge current `User`, `OAuthAccount`, `EditionOverride`, `UserDataExport`, `Book`, `UserBook`, `Work`, `WorkRanking`, `ReadingSession`, and `ReadingProgress` fields and types:
  * Are mutable defaults avoided?
  * Are works vs. editions and ISBN-10 vs. ISBN-13 canonicalization consistent across SQLite and PostgreSQL?
  * Do repository contracts preserve parity across backends?
* **Questioning Prior Trade-offs:** Explicitly list 2–4 past design decisions (e.g., error representation vs. `Optional` returns, synchronous `httpx.Client` vs. lifecycle management, dual-backend SQL parity, API schema contracts) and evaluate whether each still holds up or should be refactored before the next milestone.

### Pillar 5: Future Roadmap Friction (`docs/PLAN.md`)

* **Production & Future Evolution:** Evaluate how cleanly the current architecture supports self-hosted single-user operation (`AUTH_ENABLED=false`, `OFFICIAL_CLOUD_MODE=false`) alongside hosted cloud operation (React/Vite SPA, PostgreSQL parity, OAuth 2.0 + PKCE user scoping, reading sessions & analytics, `OFFICIAL_CLOUD_MODE` quotas/consensus, Spain/EU GDPR compliance, and multi-worker scaling).
* **Portability & Blocking Assumptions:** Check for SQLite-specific assumptions, global mutable state, or tight coupling that would hinder cloud PostgreSQL, multi-user isolation, or Docker self-hosting.

---

## 3. Required Audit Output Format

Present the audit report using this exact structure:

1. **Executive Health Summary:** Overall assessment (Healthy / Needs Attention / High Risk) and top 3 takeaways.
2. **Findings by Severity:**
   * **\[CRITICAL\]** Security leaks, data corruption risks, or crashes.
   * **\[HIGH\]** Logic bugs, silent error swallowing, or architectural blockers for upcoming milestones.
   * **\[MEDIUM\]** Edge cases, missing tests, or spec/doc inconsistencies.
   * **\[LOW / NIT\]** Code clarity, typing improvements, or minor Ruff/style polish. *(Each item must include: **Location**, **What happens**, **Why it matters**, and **Recommended fix**.)*
3. **Architecture & Past Decisions Review:** A candid critique of 2–4 foundational choices already made in the repo (pros, cons, and whether to keep or revisit them now).
4. **Open Development Questions:** 3–5 targeted design questions for the author to decide before moving to the next milestone.
5. **Recommended Action Plan:** Prioritized next steps (distinguishing what to fix *now* vs. what to defer to later milestones under YAGNI).