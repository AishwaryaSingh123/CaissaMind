"""Runs every check that can run locally, on a clean copy of the last commit.

    python scripts/ci/prepush.py

The copy means this tests exactly what a push would send, and that no .env file
or local database is used. Use the Python that has the backend requirements
installed. Ports 3000 and 8000 must be free. Exits with 1 if anything fails.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NPM = shutil.which("npm") or "npm"
NPX = shutil.which("npx") or "npx"
PY = sys.executable
TEST_ENV = {  # The same made-up values as .github/workflows/ci-core.yml
    "JWT_SECRET": "ci-only-fake-jwt-secret-not-for-production",
    "ADMIN_USERNAME": "ci-admin",
    "ADMIN_PASSWORD": "ci-only-fake-admin-password",
    "ADMIN_JWT_SECRET": "ci-only-fake-admin-jwt-secret",
    "PREMIUM_MODE": "false",
    "SKIP_MONGO_STARTUP": "true",
    "REPLAY_ENGINE": "python",
    "NN_EVAL_ENABLED": "false",
}

results: list[tuple[str, bool, float, str]] = []


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], check=True, capture_output=True, text=True).stdout.strip()


def check(name: str, command: list[str], folder: Path, logs: Path) -> bool:
    """Runs one check, keeps its output in a log, and records the result."""
    env = {**os.environ, **TEST_ENV, "PYTHON": PY, "PYTHONPATH": str(folder), "PYTHONUTF8": "1"}
    for variable in ("DATABASE_URL", "POSTGRES_URL", "FORCE_COLOR"):
        env.pop(variable, None)
    started = time.monotonic()
    log = logs / f"{name.lower().replace(' ', '-')}.log"
    with log.open("wb") as output:
        code = subprocess.run(
            command, cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.STDOUT
        ).returncode
    lines = [line for line in log.read_text(encoding="utf-8", errors="replace").splitlines() if line.strip()]
    results.append((name, code == 0, time.monotonic() - started, "\n".join(lines[-25:])))
    print(f"  {'pass' if code == 0 else 'FAIL'}  {name}", flush=True)
    return code == 0


def frontend_checks(copy: Path, logs: Path) -> None:
    frontend = copy / "frontend"
    if not check("Install packages", [NPM, "ci", "--prefer-offline", "--no-audit", "--no-fund"], frontend, logs):
        return
    with ThreadPoolExecutor() as pool:
        pool.submit(check, "Frontend unit tests", [NPM, "test"], frontend, logs)
        if check("Types and build", [NPM, "run", "build"], frontend, logs):
            check("Built site", [PY, "scripts/ci/check_dist.py"], copy, logs)
            # Downloads Chromium the first time only.
            if check("Browser install", [NPX, "playwright", "install", "chromium"], frontend, logs):
                check("Browser checks", [NPM, "run", "test:browser"], frontend, logs)


def remove(folder: Path) -> None:
    def make_writable(function, path, _error):  # Git marks its objects read-only on Windows.
        os.chmod(path, stat.S_IWRITE)
        function(path)

    try:
        shutil.rmtree(folder, onerror=make_writable)
    except OSError as error:
        print(f"Could not remove {folder}: {error}")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="replace")
    commit = git("rev-parse", "HEAD")
    print(f"Checking commit {commit[:7]}: {git('log', '-1', '--format=%s')}")
    if git("status", "--porcelain", "--untracked-files=no"):
        print("Note: uncommitted changes are NOT checked. Only the commit is.")

    work = Path(tempfile.mkdtemp(prefix="caissaminds-prepush-"))
    logs = work / "logs"
    logs.mkdir()
    # Two copies, so tests that write files cannot disturb each other.
    copies = [work / "a", work / "b"]
    for copy in copies:
        subprocess.run(["git", "clone", "-q", "--no-checkout", str(ROOT), str(copy)], check=True)
        subprocess.run(["git", "-C", str(copy), "checkout", "-q", "--detach", commit], check=True)

    pytest = [PY, "-m", "pytest", "-q", "--tb=short"]
    started = time.monotonic()
    with ThreadPoolExecutor() as pool:
        jobs = [
            pool.submit(frontend_checks, copies[0], logs),
            pool.submit(check, "Design rules", [PY, "scripts/ci/check_design_rules.py"], copies[0], logs),
            pool.submit(check, "Core tests", [*pytest, "tests/phase1", "tests/phase3", "tests/phase4"], copies[0], logs),
            pool.submit(check, "Security tests", [*pytest, "tests/phase9", "security/complete/tests"], copies[1], logs),
        ]
    for job in jobs:
        job.result()  # Raises if a check could not start at all.

    expected = {
        "Install packages", "Frontend unit tests", "Types and build", "Built site", "Browser install",
        "Browser checks", "Design rules", "Core tests", "Security tests",
    }
    failed = [result for result in results if not result[1]]
    skipped = sorted(expected - {result[0] for result in results})
    for name, _, _, tail in failed:
        print(f"\n--- {name} ---\n{tail}")

    print(f"\nSummary for {commit[:7]} ({time.monotonic() - started:.0f}s)")
    for name, passed, seconds, tail in results:
        note = tail.splitlines()[-1].strip() if passed and tail else "" if passed else "details above"
        print(f"  {'pass' if passed else 'FAIL'}  {name:<20} {seconds:4.0f}s  {note}")
    for name in skipped:
        print(f"  not run  {name}")
    if failed or skipped:
        print(f"\nNOT READY to push. Logs, screenshots and traces: {work}")
        return 1
    print("\nREADY to push.")
    remove(work)
    return 0


if __name__ == "__main__":
    sys.exit(main())
