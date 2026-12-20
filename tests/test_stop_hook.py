"""The Claude Code Stop hook (.claude/hooks/stop_checks.py).

Each test builds a throwaway git repo and swaps the real checks for a tiny
command, so the rules (skip, block, loop guard) are tested without running
the real suites.
"""
import importlib.util
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "stop_checks.py"


def load_hook():
    spec = importlib.util.spec_from_file_location("stop_checks", HOOK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def run(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    run("init", "-q", "-b", "main")
    run("config", "user.email", "test@example.com")
    run("config", "user.name", "Test")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("x = 1\n")
    (tmp_path / "README.md").write_text("hello\n")
    run("add", ".")
    run("commit", "-qm", "init")
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(tmp_path))
    return tmp_path


def invoke(hook, monkeypatch, capsys, *, active=False, passing=True, session="s1"):
    """Run the hook once; returns (exit code, stderr, how many checks ran)."""
    ran = []

    def fake_checks(root, backend, frontend):
        ran.append((backend, frontend))
        code = "0" if passing else "1"
        command = [sys.executable, "-c", f"print('boom from fake check'); raise SystemExit({code})"]
        return [("fake check", command, root)], []

    monkeypatch.setattr(hook, "checks_for", fake_checks)
    event = {"session_id": session, "stop_hook_active": active, "hook_event_name": "Stop"}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(event)))
    code = hook.main()
    return code, capsys.readouterr().err, len(ran)


def test_skips_when_no_code_changed(repo, monkeypatch, capsys):
    hook = load_hook()
    (repo / "README.md").write_text("docs only\n")
    assert invoke(hook, monkeypatch, capsys, passing=False) == (0, "", 0)


def test_a_failing_check_blocks_with_its_output_on_stderr(repo, monkeypatch, capsys):
    hook = load_hook()
    (repo / "src" / "app.py").write_text("x = 2\n")
    code, err, ran = invoke(hook, monkeypatch, capsys, passing=False)
    assert (code, ran) == (2, 1)
    assert "fake check failed" in err and "boom from fake check" in err


def test_runs_at_most_three_times_in_a_row(repo, monkeypatch, capsys):
    hook = load_hook()
    (repo / "src" / "app.py").write_text("x = 2\n")
    results = [invoke(hook, monkeypatch, capsys, active=i > 0, passing=False) for i in range(4)]
    assert [(code, ran) for code, _, ran in results] == [(2, 1), (2, 1), (2, 1), (0, 0)]
    assert "already ran 3 times in a row" in results[3][1]


def test_a_fresh_stop_starts_a_new_streak(repo, monkeypatch, capsys):
    hook = load_hook()
    (repo / "src" / "app.py").write_text("x = 2\n")
    for i in range(3):
        invoke(hook, monkeypatch, capsys, active=i > 0, passing=False)
    code, _, ran = invoke(hook, monkeypatch, capsys, active=False, passing=False)
    assert (code, ran) == (2, 1)


def test_a_pass_is_remembered_until_the_code_changes_again(repo, monkeypatch, capsys):
    hook = load_hook()
    (repo / "src" / "app.py").write_text("x = 2\n")
    assert invoke(hook, monkeypatch, capsys)[::2] == (0, 1)
    assert invoke(hook, monkeypatch, capsys)[::2] == (0, 0)  # unchanged: skipped
    (repo / "src" / "app.py").write_text("x = 3\n")
    assert invoke(hook, monkeypatch, capsys)[::2] == (0, 1)


def test_classifies_backend_and_frontend_files():
    hook = load_hook()
    assert hook.is_backend("src/agent.py") and hook.is_backend("requirements.txt")
    assert not hook.is_backend("docs/notes.md") and not hook.is_backend("frontend/vite.config.py")
    assert hook.is_frontend("frontend/src/App.tsx") and hook.is_frontend("frontend/package.json")
    assert not hook.is_frontend("frontend/dist/index.js") and not hook.is_frontend("frontend/README.md")
