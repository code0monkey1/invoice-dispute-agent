#!/usr/bin/env python3
"""Claude Code Stop hook: quick tests, type check and lint before Claude finishes.

Claude Code runs this when Claude tries to end its turn and passes a JSON
object on stdin (session_id, stop_hook_active, ...). Exit codes:

  0  let Claude stop (checks passed, or were skipped)
  2  block: the failures printed on stderr go back to Claude to fix

What runs depends on what changed since the branch left main:

  backend  (*.py, requirements.txt)  pytest -q -x
  frontend (frontend/ sources)       tsc -b, eslint, vitest run

Rules:
  * No code changed, or nothing changed since the last passing run: skip.
  * At most MAX_RUNS runs in a row. A run counts as "in a row" when Claude is
    continuing because this hook blocked it (stop_hook_active). The next run
    after that lets Claude stop and says the checks still fail.
  * The checks run in parallel and share a BUDGET_SECONDS deadline. A check
    that runs out of time is reported but does not block.

State lives in the git directory (never committed): .git/claude-stop-checks/.
Standard library only, so it runs with any python3.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MAX_RUNS = 3
BUDGET_SECONDS = 55
OUTPUT_TAIL_LINES = 40

BACKEND_PREFIXES = ("api/", "src/", "web/", "tests/", "evals/", "scripts/", ".claude/hooks/")
BACKEND_FILES = {"main.py", "requirements.txt"}
FRONTEND_SUFFIXES = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".css", ".json", ".html")


def git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else ""


def changed_files(root: Path) -> list[str]:
    """Files that differ from where the branch left main, committed or not."""
    base = ""
    for ref in ("origin/main", "main"):
        base = git(root, "merge-base", "HEAD", ref).strip()
        if base:
            break
    tracked = git(root, "diff", "--name-only", base or "HEAD").splitlines()
    untracked = git(root, "ls-files", "--others", "--exclude-standard").splitlines()
    return sorted({p for p in tracked + untracked if p})


def is_backend(path: str) -> bool:
    return path in BACKEND_FILES or (path.endswith(".py") and path.startswith(BACKEND_PREFIXES))


def is_frontend(path: str) -> bool:
    return (
        path.startswith("frontend/")
        and not path.startswith(("frontend/dist/", "frontend/node_modules/"))
        and path.endswith(FRONTEND_SUFFIXES)
    )


def fingerprint(root: Path, paths: list[str]) -> str:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.encode() + b"\0")
        file = root / path
        digest.update(file.read_bytes() if file.is_file() else b"<deleted>")
        digest.update(b"\0")
    return digest.hexdigest()


def checks_for(root: Path, backend: bool, frontend: bool) -> tuple[list[tuple[str, list[str], Path]], list[str]]:
    """The (name, command, cwd) checks to run, and notes about skipped ones."""
    checks, notes = [], []
    if backend:
        venv_python = root / ".venv" / "bin" / "python"
        python = str(venv_python) if venv_python.exists() else sys.executable
        checks.append(("backend tests (pytest)", [python, "-m", "pytest", "-q", "-x", "--tb=short", "-p", "no:cacheprovider", "-p", "no:warnings"], root))
    if frontend:
        web = root / "frontend"
        bin_dir = web / "node_modules" / ".bin"
        if not bin_dir.is_dir():
            notes.append("frontend checks skipped: run `npm ci` in frontend/ first")
        else:
            checks.append(("frontend types (tsc -b)", [str(bin_dir / "tsc"), "-b"], web))
            checks.append(("frontend lint (eslint)", [str(bin_dir / "eslint"), "."], web))
            checks.append(("frontend tests (vitest)", [str(bin_dir / "vitest"), "run"], web))
    return checks, notes


def run_check(name: str, command: list[str], cwd: Path, deadline: float) -> dict:
    timeout = max(1.0, deadline - time.monotonic())
    started = time.monotonic()
    env = {**os.environ, "CI": "1", "FORCE_COLOR": "0", "NO_COLOR": "1"}
    try:
        result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env)
        status = "passed" if result.returncode == 0 else "failed"
        output = (result.stderr or "") + (result.stdout or "")  # the tail keeps the summary
    except subprocess.TimeoutExpired as exc:
        status = "timed out"
        output = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
    except OSError as exc:
        status, output = "failed", str(exc)
    return {"name": name, "status": status, "seconds": time.monotonic() - started, "output": output}


def tail(text: str, lines: int = OUTPUT_TAIL_LINES) -> str:
    kept = text.rstrip().splitlines()[-lines:]
    return "\n".join(kept)


class State:
    """Consecutive-run counter per session, and the last passing fingerprint."""

    def __init__(self, root: Path, session_id: str):
        git_dir = git(root, "rev-parse", "--absolute-git-dir").strip()
        self.dir = Path(git_dir or root / ".git") / "claude-stop-checks"
        self.dir.mkdir(parents=True, exist_ok=True)
        safe = "".join(c for c in session_id if c.isalnum() or c in "-_") or "default"
        self.runs_file = self.dir / f"runs-{safe}"
        self.pass_file = self.dir / "last-pass"

    def runs(self) -> int:
        try:
            return int(self.runs_file.read_text().strip() or 0)
        except (OSError, ValueError):
            return 0

    def set_runs(self, count: int) -> None:
        self.runs_file.write_text(str(count))

    def last_pass(self) -> str:
        try:
            return self.pass_file.read_text().strip()
        except OSError:
            return ""

    def set_last_pass(self, value: str) -> None:
        self.pass_file.write_text(value)


def main() -> int:
    try:
        event = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError:
        event = {}
    root = Path(os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd())
    top = git(root, "rev-parse", "--show-toplevel").strip()
    if not top:
        return 0  # not a git checkout: nothing to compare against
    root = Path(top)
    state = State(root, str(event.get("session_id", "")))

    # A fresh attempt to stop (not one the hook sent back) starts a new streak.
    if not event.get("stop_hook_active"):
        state.set_runs(0)

    changed = changed_files(root)
    backend = [p for p in changed if is_backend(p)]
    frontend = [p for p in changed if is_frontend(p)]
    if not backend and not frontend:
        return 0  # no code changed

    current = fingerprint(root, backend + frontend)
    if current == state.last_pass():
        return 0  # nothing changed since the checks last passed

    runs = state.runs()
    if runs >= MAX_RUNS:
        print(
            f"Stop checks: already ran {runs} times in a row and still failing; "
            "letting Claude stop. Run them by hand: python3 .claude/hooks/stop_checks.py < /dev/null",
            file=sys.stderr,
        )
        return 0
    state.set_runs(runs + 1)

    checks, notes = checks_for(root, bool(backend), bool(frontend))
    deadline = time.monotonic() + BUDGET_SECONDS
    with ThreadPoolExecutor(max_workers=max(1, len(checks))) as pool:
        results = list(pool.map(lambda c: run_check(*c, deadline), checks))

    failed = [r for r in results if r["status"] == "failed"]
    timed_out = [r for r in results if r["status"] == "timed out"]
    summary = ", ".join(f"{r['name']} {r['status']} ({r['seconds']:.0f}s)" for r in results)

    if failed:
        print(f"Stop checks failed (run {runs + 1} of {MAX_RUNS}): {summary}", file=sys.stderr)
        for r in failed:
            print(f"\n=== {r['name']} ===\n{tail(r['output'])}", file=sys.stderr)
        print("\nFix these before finishing.", file=sys.stderr)
        return 2

    for note in notes + [f"{r['name']} timed out after {BUDGET_SECONDS}s; not blocking" for r in timed_out]:
        print(f"Stop checks: {note}", file=sys.stderr)
    if not timed_out and not notes:
        state.set_last_pass(current)
    state.set_runs(0)
    print(f"Stop checks passed: {summary}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
