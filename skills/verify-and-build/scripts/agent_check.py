"""Automated verification gate for agentic workflows in book-tracker."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "src"


def run_step(
    label: str,
    cmd: list[str],
    env: dict[str, str],
    stdin_input: str | None = None,
    timeout: int = 15,
) -> bool:
    print(f"\n=== [{label}] ===")
    print(f"$ {' '.join(cmd)}")
    try:
        result = subprocess.run(
            cmd,
            cwd=ROOT,
            env=env,
            input=stdin_input,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        print(f"[FAIL] {label} timed out after {timeout}s (possible blocking prompt).")
        return False

    if result.returncode != 0:
        print(f"[FAIL] {label} exited with code {result.returncode}")
        return False
    print(f"[PASS] {label}")
    return True


def main() -> int:
    required = [
        ROOT / "pyproject.toml",
        ROOT / "uv.lock",
        ROOT / "main.py",
        SRC / "api" / "app.py",
        SRC / "api" / "dependencies.py",
        SRC / "api" / "schemas.py",
        SRC / "api" / "security.py",
        SRC / "api" / "routes" / "books.py",
        SRC / "api" / "routes" / "works.py",
        SRC / "core" / "errors.py",
        SRC / "core" / "interfaces.py",
        SRC / "core" / "models.py",
        SRC / "core" / "normalizers.py",
        SRC / "core" / "providers.py",
        SRC / "core" / "utils.py",
        SRC / "core" / "validators.py",
        SRC / "infrastructure" / "database.py",
        SRC / "infrastructure" / "factory.py",
        SRC / "infrastructure" / "google_books.py",
        SRC / "infrastructure" / "open_library.py",
        SRC / "infrastructure" / "postgres.py",
    ]
    missing = [str(p.relative_to(ROOT)) for p in required if not p.exists()]
    if missing:
        print(f"[FAIL] Missing required project files: {missing}")
        return 1

    env = os.environ.copy()
    env["PYTHONPATH"] = (
        f"{ROOT}{os.pathsep}{env['PYTHONPATH']}" if env.get("PYTHONPATH") else str(ROOT)
    )

    # 1. Verify core, infrastructure, and API modules import cleanly
    if not run_step(
        "Import Check",
        [
            sys.executable,
            "-c",
            (
                "import src.core.errors, src.core.interfaces, src.core.models, src.core.utils, "
                "src.core.normalizers, src.core.providers, src.core.validators, "
                "src.infrastructure.database, src.infrastructure.factory, "
                "src.infrastructure.google_books, src.infrastructure.open_library, "
                "src.infrastructure.postgres, src.api.app, src.api.dependencies, "
                "src.api.schemas, src.api.security, src.api.routes.books, src.api.routes.works; "
                "print('All core, infrastructure, and API modules imported successfully.')"
            ),
        ],
        env,
    ):
        return 1

    # 2. Run Ruff linter & formatter check
    if not run_step("Ruff Lint Check", [sys.executable, "-m", "ruff", "check", "."], env):
        return 1

    if not run_step(
        "Ruff Format Check", [sys.executable, "-m", "ruff", "format", "--check", "."], env
    ):
        return 1

    # 3. Run pytest if tests/ exists
    tests_dir = ROOT / "tests"
    if tests_dir.exists() and any(tests_dir.glob("test*.py")):
        if not run_step("Pytest Suite", [sys.executable, "-m", "pytest", "-v"], env):
            return 1
    else:
        print("\n=== [Pytest Suite] ===")
        print("[SKIP] No tests/test*.py files found yet.")

    # 4. Offline CLI smoke check (verifies startup and clean quit on 'q')
    smoke_env = env.copy()
    smoke_env.setdefault("USER_AGENT", "BookTracker-SmokeTest/0.1 (contact: test@example.com)")
    smoke_env["DATABASE_URL"] = "sqlite:///:memory:"
    if not run_step(
        "CLI Smoke Check",
        [sys.executable, "main.py"],
        smoke_env,
        stdin_input="q\n",
        timeout=5,
    ):
        return 1

    print("\n[SUCCESS] All verification gates passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
