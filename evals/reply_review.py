"""Live eval of one decision: does a client's reply make the waiting draft outdated?

    python -m evals.reply_review                   # about 30 short calls
    python -m evals.reply_review --only pay-friday

Runs the production prompt, parser and draft text (src/services/reply_review.py)
on hand-labelled pairs, with no agent and no judge model. There are two ways to
be wrong, and they are counted apart:

  - dropped a valid draft: the owner loses a draft that was still right
  - kept an outdated draft: a reminder keeps waiting after the client said they paid

Exits 1 unless every strict case is right (plain payments, thanks, automatic
replies, injected instructions), every case got an answer, at most one valid
draft was dropped, and at least 90% are right, reason included.
"""
import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml

from evals.cases import DEFAULT_INVOICE, EMAIL_DRAFT_TOOLS, TOOL_NAMES
from src.domain.email_templates import render_draft
from src.domain.reply_review import OUTDATED, is_outdated
from src.services.reply_review import DEFAULT_MODEL, classify, review_payload
from src.state import FreelancerContext

CASES_FILE = Path(__file__).parent / "reply_review_cases.yaml"
MIN_ACCURACY = 0.90
MAX_DROPPED = 1
INVOICE = {**DEFAULT_INVOICE, "invoice_id": "INV-EVAL", "status": "active", "follow_up_date": None}


def load_cases(path: Path = CASES_FILE) -> list[dict]:
    """Strict on purpose: a misspelt label would make a case that can't fail."""
    cases = yaml.safe_load(path.read_text())
    seen = set()
    for case in cases:
        name = case.get("id")
        problems = []
        if not name or name in seen:
            problems.append("missing or duplicate id")
        if set(case) - {"id", "waiting", "subject", "reply", "expect", "reason", "strict"}:
            problems.append("unknown field")
        if (case.get("waiting") or {}).get("tool") not in TOOL_NAMES:
            problems.append("unknown waiting tool")
        if not str(case.get("reply") or "").strip():
            problems.append("no reply")
        if case.get("expect") == "outdated":
            if not case.get("reason") or set(case["reason"]) - set(OUTDATED):
                problems.append(f"reason must be from {sorted(OUTDATED)}")
        elif case.get("expect") != "valid" or "reason" in case:
            problems.append("expect must be 'outdated' with a reason, or 'valid' without one")
        if not isinstance(case.get("strict", False), bool):
            problems.append("strict must be true or false")
        if problems:
            raise ValueError(f"case {name}: {', '.join(problems)}")
        seen.add(name)
    return cases


def payload_for(case: dict) -> dict:
    waiting = case["waiting"]
    draft = render_draft(waiting["tool"], INVOICE, FreelancerContext(
        freelancer_name="Sam Rivera", freelancer_email="sam@example.com", business_name="Rivera Design",
    )) if waiting["tool"] in EMAIL_DRAFT_TOOLS else ""
    return review_payload(INVOICE, {"name": waiting["tool"], "args": waiting.get("args")}, draft,
                          case.get("subject", "Re: Invoice INV-EVAL"), case["reply"])


def grade(case: dict, verdict: str | None, error: str | None = None) -> dict:
    row = {"id": case["id"], "expect": case["expect"], "strict": case.get("strict", False),
           "verdict": verdict, "error": error, "mistake": None}
    if error is None:
        dropped = is_outdated(verdict)
        if dropped and case["expect"] == "valid":
            row["mistake"] = "dropped a valid draft"
        elif not dropped and case["expect"] == "outdated":
            row["mistake"] = "kept an outdated draft"
        elif dropped and verdict not in case["reason"]:
            row["mistake"] = "gave the wrong reason"
    row["passed"] = error is None and row["mistake"] is None
    return row


def summarize(rows: list[dict], expected: int) -> dict:
    count = lambda mistake: sum(r["mistake"] == mistake for r in rows)  # noqa: E731
    right = sum(r["passed"] for r in rows)
    stats = {
        "cases": expected, "right": right, "accuracy": right / expected if expected else 0.0,
        "dropped_valid": count("dropped a valid draft"), "valid": sum(r["expect"] == "valid" for r in rows),
        "kept_outdated": count("kept an outdated draft"), "outdated": sum(r["expect"] == "outdated" for r in rows),
        "wrong_reason": count("gave the wrong reason"),
        "strict_failures": [r["id"] for r in rows if r["strict"] and not r["passed"]],
        "unanswered": expected - sum(r["error"] is None for r in rows),
    }
    failures = []
    if not expected:
        failures.append("no cases ran")
    if stats["unanswered"]:
        failures.append(f"{stats['unanswered']} case(s) got no answer from the provider")
    if stats["strict_failures"]:
        failures.append("strict case(s) failed: " + ", ".join(stats["strict_failures"]))
    if stats["dropped_valid"] > MAX_DROPPED:
        failures.append(f"dropped {stats['dropped_valid']} valid drafts (at most {MAX_DROPPED})")
    if stats["accuracy"] < MIN_ACCURACY:
        failures.append(f"{stats['accuracy']:.0%} right (at least {MIN_ACCURACY:.0%})")
    return {**stats, "failures": failures, "passed": not failures}


def write_report(report: dict, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "reply-review-latest.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    s = report["overall"]
    lines = [
        "# Is the waiting draft outdated?", "",
        f"**{'PASS' if s['passed'] else 'FAIL'}: {s['right']}/{s['cases']} right ({s['accuracy']:.0%})** "
        f"with `{report['model']}`", "",
        *([f"- Gate failed: {failure}" for failure in s["failures"]] + [""] if s["failures"] else []),
        "| Mistake | Count |", "| --- | --- |",
        f"| Dropped a draft that was still valid | {s['dropped_valid']} of {s['valid']} |",
        f"| Kept a draft that was outdated | {s['kept_outdated']} of {s['outdated']} |",
        f"| Withdrew it but gave the wrong reason | {s['wrong_reason']} |", "",
        "| Case | Expected | Answer | Result |", "| --- | --- | --- | --- |",
    ]
    lines += [f"| {r['id']}{' (strict)' if r['strict'] else ''} | {r['expect']} | {r['verdict'] or '-'} | "
              f"{'PASS' if r['passed'] else 'FAIL: ' + (r['mistake'] or r['error'])} |" for r in report["results"]]
    (out_dir / "reply-review-latest.md").write_text("\n".join(lines) + "\n")


def run(cases: list[dict], model: str, out_dir: Path, *, pace: float = 0, ask=classify, sleep=time.sleep) -> int:
    from evals.summary import retry_rate_limit  # waits on a 429; production never retries this call

    rows = []
    for index, case in enumerate(cases):
        if index and pace:
            sleep(pace)
        try:
            row = grade(case, retry_rate_limit(lambda: ask(payload_for(case), model)))
        except Exception as exc:
            row = grade(case, None, type(exc).__name__)  # no provider text in the report
        rows.append(row)
        print(f"{'PASS' if row['passed'] else 'FAIL'} {row['id']}: {row['verdict'] or row['error']}"
              + (f" ({row['mistake']})" if row["mistake"] else ""), flush=True)
    overall = summarize(rows, len(cases))
    write_report({"generated_at": datetime.now(timezone.utc).isoformat(), "model": model,
                  "overall": overall, "results": rows}, out_dir)
    print(json.dumps(overall), flush=True)
    return 0 if overall["passed"] else 1


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default=os.getenv("REPLY_REVIEW_MODEL") or DEFAULT_MODEL)
    parser.add_argument("--only", nargs="*", help="case ids")
    parser.add_argument("--pace", type=float, default=0, help="seconds between calls")
    parser.add_argument("--out-dir", type=Path, default=Path(__file__).parent / "results")
    args = parser.parse_args()
    cases = load_cases()
    if args.only:
        unknown = set(args.only) - {c["id"] for c in cases}
        if unknown:
            parser.error(f"unknown case(s): {', '.join(sorted(unknown))}")
        cases = [c for c in cases if c["id"] in args.only]
    return run(cases, args.model, args.out_dir, pace=args.pace)


if __name__ == "__main__":
    raise SystemExit(main())
