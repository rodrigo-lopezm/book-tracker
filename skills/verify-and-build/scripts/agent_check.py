"""Automated verification gate for agentic workflows in book-tracker."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "src"
FRONTEND = ROOT / "frontend"


def _find_npm() -> tuple[str | None, str | None]:
    """Return (npm_executable, bin_dir_to_prepend) across platforms."""
    candidates = ["npm.cmd", "npm"] if os.name == "nt" else ["npm"]
    for name in candidates:
        resolved = shutil.which(name)
        if resolved:
            return resolved, str(Path(resolved).parent)

    if os.name == "nt":
        local_app_data = os.environ.get("LOCALAPPDATA", "")
        fallback_dirs = [
            Path(local_app_data) / "Programs" / "nodejs" if local_app_data else None,
            Path(r"C:\Program Files\nodejs"),
        ]
        for folder in fallback_dirs:
            if folder is None:
                continue
            npm_cmd = folder / "npm.cmd"
            if npm_cmd.exists():
                return str(npm_cmd), str(folder)

    return None, None


def run_step(
    label: str,
    cmd: list[str],
    env: dict[str, str],
    stdin_input: str | None = None,
    timeout: int = 15,
    cwd: Path = ROOT,
) -> bool:
    print(f"\n=== [{label}] ===")
    print(f"$ {' '.join(cmd)}")
    try:
        result = subprocess.run(
            cmd,
            cwd=cwd,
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
        ROOT / "scripts" / "normalize_catalog.py",
        SRC / "api" / "app.py",
        SRC / "api" / "auth.py",
        SRC / "api" / "cloud.py",
        SRC / "api" / "dependencies.py",
        SRC / "api" / "schemas.py",
        SRC / "api" / "security.py",
        SRC / "api" / "updates.py",
        SRC / "api" / "routes" / "analytics.py",
        SRC / "api" / "routes" / "auth.py",
        SRC / "api" / "routes" / "books.py",
        SRC / "api" / "routes" / "goals.py",
        SRC / "api" / "routes" / "shelves.py",
        SRC / "api" / "routes" / "system.py",
        SRC / "api" / "routes" / "works.py",
        SRC / "core" / "analytics.py",
        SRC / "core" / "backup_restore.py",
        SRC / "core" / "consensus.py",
        SRC / "core" / "csv_migration.py",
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
        SRC / "infrastructure" / "oauth.py",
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
                "import src.core.analytics, src.core.backup_restore, src.core.consensus, "
                "src.core.csv_migration, src.core.errors, "
                "src.core.interfaces, src.core.models, src.core.utils, src.core.normalizers, "
                "src.core.providers, src.core.validators, src.infrastructure.database, "
                "src.infrastructure.factory, src.infrastructure.google_books, "
                "src.infrastructure.oauth, src.infrastructure.open_library, "
                "src.infrastructure.postgres, src.api.app, src.api.auth, src.api.cloud, "
                "src.api.dependencies, src.api.schemas, src.api.security, src.api.updates, "
                "src.api.routes.analytics, src.api.routes.auth, src.api.routes.books, "
                "src.api.routes.goals, src.api.routes.shelves, src.api.routes.system, "
                "src.api.routes.works, scripts.normalize_catalog; "
                "print('All core, infrastructure, API, and script modules imported successfully.')"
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
        if not run_step("Pytest Suite", [sys.executable, "-m", "pytest", "-v"], env, timeout=60):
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

    # 5. Frontend checks (typecheck, lint, Vitest, production Vite build)
    if (FRONTEND / "package.json").exists():
        npm_exe, node_dir = _find_npm()
        if npm_exe is None:
            print("\n=== [Frontend Verification] ===")
            print("[FAIL] Node.js / npm not found. Install Node.js LTS to verify frontend/.")
            return 1
        if not (FRONTEND / "node_modules").exists():
            print("\n=== [Frontend Verification] ===")
            print("[FAIL] frontend/node_modules missing. Run 'npm ci' inside frontend/.")
            return 1

        frontend_env = env.copy()
        if node_dir:
            frontend_env["PATH"] = f"{node_dir}{os.pathsep}{frontend_env.get('PATH', '')}"

        frontend_steps = [
            ("Frontend Typecheck", [npm_exe, "run", "typecheck"], 60),
            ("Frontend Lint", [npm_exe, "run", "lint"], 60),
            ("Frontend Tests (Vitest)", [npm_exe, "test"], 90),
            ("Frontend Build", [npm_exe, "run", "build"], 90),
        ]
        for label, cmd, step_timeout in frontend_steps:
            if not run_step(label, cmd, frontend_env, timeout=step_timeout, cwd=FRONTEND):
                return 1

    print("\n[SUCCESS] All verification gates passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
