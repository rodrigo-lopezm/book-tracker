---
name: git-github-sync
description: Enforces a feature-branch workflow, runs the automated verification gate, guards against secret/data leaks, creates atomic Conventional Commits, pushes to GitHub, and opens/updates Pull Requests via gh CLI. Use whenever the user asks to save, commit, push, branch, or sync with GitHub.
---

# Git & GitHub Sync Workflow (Branch-First)

Follow these steps strictly in order:

## 1. Branch Verification & Creation (Never Commit Directly to `main`)
1. Check the active branch:
   ```bash
   git branch --show-current
   ```
2. **Protect `main` / `master` & Linear History:** Never commit feature work, fixes, or refactors directly to `main` (unless the user explicitly instructs a direct commit to `main`). The `protect-main` ruleset enforces **required linear history**—never merge `main` into a feature branch (always use `git rebase origin/main`), and merge PRs via **Squash and merge** or **Rebase and merge**.
3. If currently on `main` (or starting a new unit of work), create and switch to a descriptive branch first:
   * `feat/<short-kebab-summary>` (e.g., `feat/cli-interaction`, `feat/sqlite-catalog`)
   * `fix/<short-kebab-summary>` (e.g., `fix/isbn10-checksum`)
   * `docs/<short-kebab-summary>` (e.g., `docs/self-hosting-guide`)
   * `chore/<short-kebab-summary>` (e.g., `chore/agentic-setup`)
   ```bash
   git checkout -b <type>/<short-kebab-summary>
   ```

## 2. Pre-Commit Verification & Milestone Audit Gate
Run the mandatory `skills/verify-and-build/SKILL.md` verification script before staging anything:
```bash
uv run python skills/verify-and-build/scripts/agent_check.py
```
Abort immediately if any check fails; fix the issues and re-run before touching Git.

If this work finishes a milestone in `docs/PLAN.md`, ensure the obligatory `skills/codebase-auditor/SKILL.md` audit (across both the codebase and documentation such as `AGENTS.md`, `docs/PLAN.md`, `README.md`, and `docs/guides/`) and any required remediations have been completed and re-verified before committing or opening the final PR.

## 3. Inspect Working Tree & Guard Against Leaks
Inspect modified and untracked files:
```bash
git status
git diff --stat
```
Ensure **none** of the following are tracked or staged:
* `.env` or `.env.*` (only `.env.example` may be tracked)
* Personal emails or real `USER_AGENT` contact strings inside staged diffs
* `data/*.db`, `*.db`, `*.sqlite`, `*.sqlite3`
* `.venv/`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `.idea/`

## 4. Atomic Conventional Commit
Stage only relevant source, test, documentation, deployment, and configuration files (`main.py`, `src/`, `frontend/`, `tests/`, `docs/`, `skills/`, `scripts/`, `.github/`, `Dockerfile`, `docker-compose.yml`, `docker-compose.ghcr.yml`, `render.yaml`, `fly.toml`, `.dockerignore`, `LICENSE`, `pyproject.toml`, `uv.lock`, `AGENTS.md`, `README.md`, `.gitignore`, `.aiignore`, `.env.example`).

Write a concise **Conventional Commit** message matching the branch scope:
* `feat(cli): implement interactive ISBN lookup loop`
* `fix(utils): handle lowercase x in ISBN-10 validation`
* `test(cli): add unit tests for book display formatter`
* `docs(plan): mark milestone 2 steps completed`
* `chore(skills): add verify-and-build and branch-first git workflow`

## 5. Push Branch & Open / Update Pull Request
1. Push the current feature branch to origin:
   ```bash
   git push -u origin HEAD
   ```
2. If working on a feature branch (not `main`) and GitHub CLI is authenticated (`gh auth status`; on Windows check `C:\Program Files\GitHub CLI\gh.exe` if `gh` is not on `PATH`), check for an existing PR or create one targeting `main` (or the parent branch if stacked on an open PR):
   ```bash
   gh pr view || gh pr create --base main --title "<Conventional Commit title>" --body "## Summary\n- ...\n\n## Verification\n- \`uv run python skills/verify-and-build/scripts/agent_check.py\` passed"
   ```
3. If `gh` CLI is not installed or authenticated, output the pushed branch name along with a ready-to-copy PR title and summary so the user can open it on GitHub in one click.