"""One hash over everything a live AI check depends on, for reusing its result in CI.

    python scripts/eval_key.py agent     # python -m evals.run
    python scripts/eval_key.py summary   # python -m evals.summary
    python scripts/eval_key.py payment-proof   # python -m evals.payment_proof

The same hash means the check would run the same code, prompts and cases, with
the same packages, models and settings. Code is found by following imports from the
check's entry point, inside functions too, so a new module counts by itself.
Data files can't be found that way: list them in SUITES.
"""
import ast
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parent.parent
SUITES = {
    "agent": {
        "entry": "evals/run.py",
        "data": ("src/prompts/**/*.txt", "evals/golden/*.yaml", "evals/results/baseline.json"),
        "models": ("GROQ_MODEL", "EVAL_JUDGE_MODEL"),
    },
    "summary": {
        "entry": "evals/summary.py",
        "data": ("src/prompts/v1/conversation_summary.txt", "evals/summary_*.json"),
        "models": ("SUMMARY_MODEL", "SUMMARY_JUDGE_MODEL"),
    },
    "payment-proof": {
        "entry": "evals/payment_proof.py",
        "data": ("src/prompts/v1/payment_proof.txt", "evals/payment_proof_cases.yaml"),
        "models": ("PAYMENT_PROOF_MODEL",),
    },
}
SHARED = (".python-version", "scripts/eval_key.py")
WORKFLOW = ".github/workflows/evals.yml"


def _module_files(name: str) -> list[Path]:
    """The repository files Python runs to import `name`, parent packages included."""
    parts = name.split(".")
    found = []
    for end in range(1, len(parts) + 1):
        base = ROOT.joinpath(*parts[:end])
        found += [path for path in (base / "__init__.py", base.with_suffix(".py")) if path.is_file()]
    return found


def _imports(path: Path) -> list[Path]:
    package = path.relative_to(ROOT).parent.parts
    files = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[:len(package) - node.level + 1] if node.level else ()
            module = ".".join([*base, *([node.module] if node.module else [])])
            names = [module, *(f"{module}.{alias.name}" for alias in node.names)]
        else:
            continue
        for name in names:
            files += _module_files(name)
    return files


def inputs(suite: str) -> list[Path]:
    settings = SUITES[suite]
    entry = ROOT / settings["entry"]
    waiting, seen = [entry, *_module_files(settings["entry"].split("/")[0])], set()
    while waiting:
        path = waiting.pop()
        if path not in seen:
            seen.add(path)
            waiting += _imports(path)
    for pattern in settings["data"]:
        matches = list(ROOT.glob(pattern))
        if not matches:
            raise FileNotFoundError(f"No files match {pattern}: update SUITES in scripts/eval_key.py")
        seen.update(matches)
    return sorted(seen | {ROOT / name for name in SHARED})


def key(suite: str) -> str:
    digest = hashlib.sha256()
    for path in inputs(suite):
        digest.update(f"{path.relative_to(ROOT)} {hashlib.sha256(path.read_bytes()).hexdigest()}\n".encode())
    for package in sorted(f"{d.metadata['Name']}=={d.version}" for d in importlib.metadata.distributions()):
        digest.update(f"{package}\n".encode())
    # How the check is run. Only its own job: another check's job can't affect it.
    job = yaml.safe_load((ROOT / WORKFLOW).read_text(encoding="utf-8"))["jobs"][f"{suite}-evaluation"]
    digest.update(json.dumps(job, sort_keys=True).encode())
    for name in SUITES[suite]["models"]:
        digest.update(f"{name}={os.getenv(name, '')}\n".encode())
    return digest.hexdigest()


if __name__ == "__main__":
    print(key(sys.argv[1]))
