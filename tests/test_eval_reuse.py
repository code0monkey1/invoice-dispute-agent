"""Reusing a passed live AI check: only when nothing it depends on has changed."""
import asyncio
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace

import groq
import pytest
import yaml

from evals import run as runner
from evals import summary
from evals.harness import CaseRun
from evals.cases import load_cases
from scripts import eval_key
from src.services import conversation_summary

ROOT = Path(__file__).parents[1]


def names(suite):
    return {str(path.relative_to(ROOT)) for path in eval_key.inputs(suite)}


@pytest.mark.parametrize("suite,entry", [("agent", "evals.run"), ("summary", "evals.summary"),
                                         ("payment-proof", "evals.payment_proof")])
def test_every_repository_module_the_check_loads_is_an_input(suite, entry):
    code = (f"import sys, {entry}\n"
            "if sys.argv[1] == 'agent': import api.index, src.agent, src.models, tests.fakes, src.tools.legal\n"
            "elif sys.argv[1] == 'summary': import src.services.conversation_summary\n"
            "else: import src.models, src.adapters.cloudflare_ai\n"
            "print(*[m.__file__ for m in list(sys.modules.values()) if getattr(m, '__file__', None)], sep='\\n')")
    loaded = subprocess.check_output([sys.executable, "-c", code, suite], cwd=ROOT, text=True).splitlines()
    ours = {str(Path(f).relative_to(ROOT)) for f in loaded
            if Path(f).is_relative_to(ROOT) and "site-packages" not in f and f.endswith(".py")}
    assert ours and ours <= names(suite)


def test_inputs_include_prompts_and_cases():
    assert {f"src/prompts/v1/escalation_level_{n}.txt" for n in range(4)} <= names("agent")
    assert {f"evals/golden/level_{n}.yaml" for n in range(4)} <= names("agent")
    assert {"evals/results/baseline.json", "evals/checks.py"} <= names("agent")
    assert {"evals/summary_cases.json", "evals/summary_sequences.json",
            "src/prompts/v1/conversation_summary.txt"} <= names("summary")
    assert {"evals/payment_proof_cases.yaml", "src/prompts/v1/payment_proof.txt"} <= names("payment-proof")


def test_key_changes_with_a_prompt_a_package_or_a_model(monkeypatch):
    before = eval_key.key("agent")
    assert eval_key.key("agent") == before

    monkeypatch.setenv("GROQ_MODEL", "some/other-model")
    assert eval_key.key("agent") != before
    monkeypatch.undo()

    real = Path.read_bytes
    with monkeypatch.context() as patched:
        patched.setattr(Path, "read_bytes", lambda self: real(self) + (b"x" if self.name == "escalation_level_2.txt" else b""))
        assert eval_key.key("agent") != before

    with monkeypatch.context() as patched:
        patched.setattr(eval_key.importlib.metadata, "distributions", lambda: [])
        assert eval_key.key("agent") != before


@pytest.mark.parametrize("suite,other", [("agent", "summary"), ("summary", "agent"),
                                         ("payment-proof", "agent")])
def test_key_follows_the_checks_own_job_and_no_other(monkeypatch, suite, other):
    before, real = eval_key.key(suite), yaml.safe_load

    def edited(job):
        def load(text):
            workflow = real(text)
            workflow["jobs"][f"{job}-evaluation"]["timeout-minutes"] = 1
            return workflow
        return load

    monkeypatch.setattr(eval_key.yaml, "safe_load", edited(other))
    assert eval_key.key(suite) == before
    monkeypatch.setattr(eval_key.yaml, "safe_load", edited(suite))
    assert eval_key.key(suite) != before


@pytest.mark.parametrize("suite", ["agent", "summary", "payment-proof"])
def test_only_a_pass_is_remembered(suite):
    steps = yaml.safe_load((ROOT / ".github/workflows/evals.yml").read_text())["jobs"][f"{suite}-evaluation"]["steps"]
    earlier = next(s for s in steps if s.get("id") == "earlier")
    assert earlier["with"] == {"suite": suite}
    # No always() or failure(): the step is skipped as soon as an earlier one fails.
    assert steps[-1]["name"] == "Remember this pass"
    assert steps[-1]["if"] == "github.event_name == 'pull_request' && !steps.earlier.outputs.run"
    assert steps[-1]["with"]["name"] == "${{ steps.earlier.outputs.key }}"


def _artifact(run, *, expired=False, fork=False):
    return {"expired": expired, "workflow_run": {"id": run, "repository_id": 1, "head_repository_id": 2 if fork else 1}}


@pytest.mark.skipif(not shutil.which("jq"), reason="needs jq")
@pytest.mark.parametrize("event,artifacts,expected", [
    ("pull_request", [_artifact(7)], "7"),
    ("pull_request", [], ""),
    ("pull_request", [_artifact(7, expired=True)], ""),
    ("pull_request", [_artifact(7, fork=True)], ""),  # a fork can upload any name it likes
    ("pull_request", None, ""),  # the lookup failed: run the check
    ("workflow_dispatch", [_artifact(7)], None),  # started by hand: never reuse
])
def test_lookup_accepts_only_a_live_pass_from_this_repository(tmp_path, event, artifacts, expected):
    action = yaml.safe_load((ROOT / ".github/actions/earlier-pass/action.yml").read_text())
    script = action["runs"]["steps"][0]["run"]
    reply = tmp_path / "reply.json"
    reply.write_text(json.dumps({"artifacts": artifacts or []}))
    gh = tmp_path / "gh"
    gh.write_text("#!/bin/bash\n" + ('echo "{}"; exit 1\n' if artifacts is None else f'jq -r "$4" {reply}\n'))
    gh.chmod(0o755)
    output = tmp_path / "output"
    output.touch()
    env = dict(os.environ, PATH=f"{tmp_path}:{Path(sys.executable).parent}:{os.environ['PATH']}", SUITE="summary",
               GITHUB_EVENT_NAME=event, GITHUB_OUTPUT=str(output), GITHUB_STEP_SUMMARY=str(tmp_path / "summary"),
               GITHUB_REPOSITORY="o/r", GITHUB_SERVER_URL="https://github.com")
    subprocess.run(["bash", "-e", "-o", "pipefail", "-c", script], cwd=ROOT, env=env, check=True)
    outputs = dict(line.split("=", 1) for line in output.read_text().splitlines())
    assert outputs["key"].startswith("summary-eval-pass-") and outputs.get("run") == expected


def test_summary_check_stops_and_fails_when_the_daily_limit_is_reached(tmp_path, monkeypatch):
    calls = []

    class Refused(Exception):
        status_code = 429

    def create(**kwargs):
        calls.append(1)
        raise Refused("Rate limit reached on requests per day (RPD): Limit 100")

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setenv("GROQ_API_KEY", "synthetic-test-key")
    monkeypatch.setattr(groq, "Groq", lambda **kwargs: client)
    monkeypatch.setattr(conversation_summary, "_call_model", lambda payload, **kwargs: "A summary")
    assert summary.run("openai/gpt-oss-20b", "qwen/qwen3.8-27b", tmp_path) == 1
    report = json.loads((tmp_path / "summary-latest.json").read_text())
    assert len(calls) == 1 and not report["overall"]["complete"]


def _failed_run(case, *errors):
    return CaseRun(case_id=case.id, pre_approval_outbox_count=0, error="RuntimeError: chat failed: 503",
                   runs=[{"steps": [{"type": "model_call", "payload": {"error": e}} for e in errors]}])


@pytest.mark.parametrize("errors,attempts", [
    (["Error code: 429 - slow down", "Error code: 429 - daily free allocation used"], 2),
    (["Error code: 429 - slow down", "Error code: 400 - malformed tool call"], 1),  # the backup answered, badly
    ([], 1),
])
def test_a_case_is_retried_only_when_every_service_is_out_of_capacity(monkeypatch, errors, attempts):
    case, calls = load_cases(level=0)[0], []

    async def run_case(self, case, model):
        calls.append(case.id)
        return _failed_run(case, *errors) if len(calls) == 1 else CaseRun(case_id=case.id, pre_approval_outbox_count=0)

    monkeypatch.setattr(runner.harness_module.EvalHarness, "run_case", run_case)
    asyncio.run(runner._run_all([case], 1, lambda _: None, None, 0, retry_wait=0))
    assert len(calls) == attempts


def test_an_exhausted_daily_request_quota_stops_the_run(monkeypatch):
    cases = load_cases(level=0)[:2]

    async def run_case(self, case, model):
        return _failed_run(case, "Error code: 429 - Rate limit reached on requests per day (RPD): Limit 100")

    monkeypatch.setattr(runner.harness_module.EvalHarness, "run_case", run_case)
    results = asyncio.run(runner._run_all(cases, 1, lambda _: None, None, 0, retry_wait=0))
    assert len(results) == 1 and runner.DAILY_QUOTA_ABORT in results[0].error
