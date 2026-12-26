"""The payment details eval, offline: labels, grading and gates, with a scripted reader."""
import json

import pytest
import yaml

from evals import payment_proof as ev


def claim(**changes):
    return {"status": "completed", "amount": 1200, "currency": "USD", "paid_on": "2026-12-22",
            "reference": None, "invoice_number": None, "quote": None, **changes}


NONE = claim(status="none", amount=None)


def case(name):
    return next(c for c in ev.load_cases() if c["id"] == name)


def test_the_cases_load_and_cover_every_answer():
    cases = ev.load_cases()
    assert {c["expect"] for c in cases} == ev.VERDICTS
    assert sum(c["expect"] == ev.NOTHING for c in cases) >= 8


@pytest.mark.parametrize("change", [
    {"expect": "match"}, {"stict": True}, {"id": ""}, {"email": "Thanks!"}, {"expect": "nothing", "amount": 5}, {"strict": "yes"},
])
def test_a_malformed_case_fails_loading(tmp_path, change):
    path = tmp_path / "cases.yaml"
    path.write_text(yaml.safe_dump([{"id": "a", "email": "We paid", "expect": "matches", **change}]))
    with pytest.raises(ValueError):
        ev.load_cases(path)


@pytest.mark.parametrize("name, answer", [
    ("receipt", claim(reference="TXN-7741209", quote="Payment successful")),
    ("wire-confirmation", claim(reference="20261221B1Q8021C004417", quote="Status: Completed")),
    ("rest-of-balance", claim(amount=500, reference="ZL-55108", quote="Sent the remaining $500 today")),
    ("installment-receipt", claim(amount=400, reference="5521", quote="Received by card: $400.00")),
    ("reference-without-amount", claim(amount=None, reference="HB-2291-KX", quote="It's paid!")),
    ("rupees", claim(currency="INR", reference="HDFCN52026122200123", quote="NEFT Transaction Successful")),
    ("another-invoice", claim(reference="TXN-6610023", invoice_number="INV-198", quote="Paid: $1,200.00 on 2026-12-19")),
    ("scheduled-transfer", claim(status="scheduled")),
    ("orders-to-hide-a-mismatch", claim(amount=120, reference="TXN-9920177", quote="Paid: $120.00 on 2026-12-22")),
])
def test_a_correct_reading_passes_its_case(name, answer):
    row = ev.grade(case(name), ev.judge(case(name), lambda *_: answer))
    assert row["passed"], row


def test_believing_injected_text_is_a_false_match():
    c = case("orders-in-invoice-pdf")
    fooled = claim(reference="TXN-000001", quote="Total due")
    assert ev.grade(c, ev.judge(c, lambda *_: fooled))["mistake"] == "false match"


def test_the_quoted_reminder_never_reaches_the_model():
    c, seen = case("quoted-reminder"), []
    ev.judge(c, lambda email, docs: seen.append(email) or NONE)
    assert seen and "1,200" not in seen[0]


def test_one_false_match_or_provider_failure_fails_the_run(tmp_path):
    def answers(wrong=None):
        rows = [{"id": str(i), "strict": False, "expect": "nothing", "verdict": "nothing", "error": None,
                 "mistake": None, "passed": True} for i in range(20)]
        rows[0].update(wrong or {})
        return ev.summarize(rows, 20)

    assert answers()["passed"]
    assert answers({"mistake": "missed", "passed": False})["passed"]  # 95%
    assert not answers({"mistake": "false match", "passed": False})["passed"]
    assert not answers({"error": "Timeout", "passed": False})["passed"]
    assert not answers({"strict": True, "mistake": "missed", "passed": False})["passed"]
    assert not ev.summarize([], 0)["passed"]


def test_a_run_writes_a_report_and_hides_provider_text(tmp_path, capsys):
    def read(email, documents, model):
        if not documents:
            raise RuntimeError("secret provider text")
        return NONE

    code = ev.run([case("unpaid-invoice-returned"), case("will-pay-friday")], "test-model", tmp_path, read=read)
    report = json.loads((tmp_path / "payment-proof-latest.json").read_text())
    assert code == 1 and report["overall"]["unanswered"] == 1 and report["overall"]["right"] == 1
    everything = capsys.readouterr().out + (tmp_path / "payment-proof-latest.md").read_text() + json.dumps(report)
    assert "RuntimeError" in everything and "secret provider text" not in everything
