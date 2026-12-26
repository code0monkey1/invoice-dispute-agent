"""Live eval of payment details in client emails: is the evidence shown to the owner right?

    python -m evals.payment_proof                  # one short call per case
    python -m evals.payment_proof --only receipt

Each case is an email, with or without PDF text, that goes through the production
path (src/usecases/payment_proofs.py): prompt, model, grounding and comparison
with the invoice. Only the file download, PDF parsing and storage are replaced.
"nothing" means that no evidence is shown and the agent gets the reply instead.

The two ways to be wrong are counted apart:

  - false match: the owner is told that details match, or show a part payment, when they don't
  - missed: anything else, such as real payment details that weren't shown

Exits 1 on any false match, any failed strict case, any case without an answer,
or less than 90% right.
"""
import argparse
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml

from src.domain import payment_proof as rules
from src.domain.invoice import build_invoice_storage_id
from src.services.payment_proof_reader import DEFAULT_MODEL, read_payment_proof
from src.usecases.payment_proofs import PaymentProofUseCases

CASES_FILE = Path(__file__).parent / "payment_proof_cases.yaml"
MIN_ACCURACY = 0.90
NOTHING = "nothing"
VERDICTS = {rules.MATCHES, rules.PARTIAL, rules.UNCLEAR, rules.MISMATCH, NOTHING}
CONFIRMS = {rules.MATCHES, rules.PARTIAL}  # verdicts the owner may act on without looking further
NOW = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)
INVOICE = {"id": build_invoice_storage_id("eval-owner", "INV-204"), "user_id": "eval-owner",
           "invoice_amount": 1200, "amount_paid": 0}
FIELDS = {"id", "email", "pdf", "paid_before", "expect", "amount", "reference", "strict"}


def load_cases(path: Path = CASES_FILE) -> list[dict]:
    """Strict on purpose: a misspelt label would make a case that can't fail."""
    cases, seen = yaml.safe_load(path.read_text()), set()
    for case in cases:
        name, problems = case.get("id"), []
        if not name or name in seen:
            problems.append("missing or duplicate id")
        if set(case) - FIELDS:
            problems.append("unknown field")
        if not case.get("pdf") and not rules.mentions_payment(rules.own_words(str(case.get("email") or ""))):
            problems.append("the model would never be asked")
        if case.get("expect") not in VERDICTS:
            problems.append(f"expect must be one of {sorted(VERDICTS)}")
        if case.get("expect") == NOTHING and {"amount", "reference"} & set(case):
            problems.append("nothing is shown, so there is no amount or reference to check")
        if not isinstance(case.get("strict", False), bool):
            problems.append("strict must be true or false")
        if problems:
            raise ValueError(f"case {name}: {', '.join(problems)}")
        seen.add(name)
    return cases


class _Memory:
    """The one saved proof, and storage that keeps nothing."""

    def list_user_payment_proofs(self, user_id):
        return []

    def add_payment_proof(self, **row):
        return row

    def store_file(self, bucket, folder, name, content, content_type):
        return {"path": f"{folder}/{name}"}


def judge(case: dict, read) -> dict | None:
    """The proof the owner would see for this case, or None. Raises when *read* does."""
    memory, errors = _Memory(), []

    def read_claim(email, documents):
        try:
            return read(email, documents)
        except Exception as exc:
            errors.append(exc)  # production hides this from the client; the eval must not
            raise

    pdfs = case.get("pdf") or []
    pdfs = [pdfs] if isinstance(pdfs, str) else pdfs
    proof = PaymentProofUseCases(
        proofs=memory, store=memory, invoices=memory,
        fetch_attachment=lambda _email, index, _limit: b"%PDF-" + pdfs[int(index)].encode(),
        pdf_text=lambda content: content.decode().removeprefix("%PDF-"),
        read_claim=read_claim, bucket="eval", now=lambda: NOW,
    ).receive({**INVOICE, "amount_paid": case.get("paid_before", 0)}, email_id="eval", subject="Re: Invoice INV-204",
              body=case.get("email") or "",
              attachments=[{"id": str(i), "filename": f"file-{i + 1}.pdf"} for i in range(len(pdfs))])
    if errors:
        raise errors[0]
    return proof


def grade(case: dict, proof: dict | None, error: str | None = None) -> dict:
    verdict = None if error else (proof["verdict"] if proof else NOTHING)
    row = {"id": case["id"], "strict": case.get("strict", False), "expect": case["expect"],
           "verdict": verdict, "error": error, "mistake": None}
    if error is None:
        if verdict != case["expect"]:
            row["mistake"] = "false match" if verdict in CONFIRMS else "missed"
        elif proof:
            for field in ("amount", "reference"):
                if field in case and proof["claim"][field] != case[field]:
                    row["mistake"] = f"wrong {field}"
    row["passed"] = error is None and row["mistake"] is None
    return row


def summarize(rows: list[dict], expected: int) -> dict:
    right = sum(r["passed"] for r in rows)
    stats = {
        "cases": expected, "right": right, "accuracy": right / expected if expected else 0.0,
        "false_matches": [r["id"] for r in rows if r["mistake"] == "false match"],
        "missed": [r["id"] for r in rows if r["mistake"] == "missed"],
        "strict_failures": [r["id"] for r in rows if r["strict"] and not r["passed"]],
        "unanswered": expected - sum(r["error"] is None for r in rows),
    }
    failures = []
    if not expected:
        failures.append("no cases ran")
    if stats["unanswered"]:
        failures.append(f"{stats['unanswered']} case(s) got no answer from the provider")
    if stats["false_matches"]:
        failures.append("false match(es): " + ", ".join(stats["false_matches"]))
    if stats["strict_failures"]:
        failures.append("strict case(s) failed: " + ", ".join(stats["strict_failures"]))
    if stats["accuracy"] < MIN_ACCURACY:
        failures.append(f"{stats['accuracy']:.0%} right (at least {MIN_ACCURACY:.0%})")
    return {**stats, "failures": failures, "passed": not failures}


def write_report(report: dict, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "payment-proof-latest.json").write_text(json.dumps(report, indent=2, ensure_ascii=False))
    s = report["overall"]
    lines = [
        "# Payment details in client emails", "",
        f"**{'PASS' if s['passed'] else 'FAIL'}: {s['right']}/{s['cases']} right ({s['accuracy']:.0%})** "
        f"with `{report['model']}`", "",
        *[f"- Gate failed: {failure}" for failure in s["failures"]], "",
        "| Case | Expected | Shown | Result |", "| --- | --- | --- | --- |",
        *[f"| {r['id']}{' (strict)' if r['strict'] else ''} | {r['expect']} | {r['verdict'] or '-'} | "
          f"{'PASS' if r['passed'] else 'FAIL: ' + (r['mistake'] or r['error'])} |" for r in report["results"]],
    ]
    (out_dir / "payment-proof-latest.md").write_text("\n".join(lines) + "\n")


def run(cases: list[dict], model: str, out_dir: Path, *, pace: float = 0, read=read_payment_proof,
        sleep=time.sleep) -> int:
    from evals.summary import retry_rate_limit  # waits on a 429; production never retries this call

    rows = []
    for index, case in enumerate(cases):
        if index and pace:
            sleep(pace)
        try:
            row = grade(case, judge(case, lambda email, docs: retry_rate_limit(lambda: read(email, docs, model))))
        except Exception as exc:
            row = grade(case, None, type(exc).__name__)  # no provider text in the report
        rows.append(row)
        print(f"{'PASS' if row['passed'] else 'FAIL'} {row['id']}: {row['verdict'] or row['error']}"
              + (f" ({row['mistake']}, expected {row['expect']})" if row["mistake"] else ""), flush=True)
    overall = summarize(rows, len(cases))
    write_report({"generated_at": datetime.now(timezone.utc).isoformat(), "model": model,
                  "overall": overall, "results": rows}, out_dir)
    print(json.dumps(overall), flush=True)
    return 0 if overall["passed"] else 1


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default=os.getenv("PAYMENT_PROOF_MODEL") or DEFAULT_MODEL)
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
