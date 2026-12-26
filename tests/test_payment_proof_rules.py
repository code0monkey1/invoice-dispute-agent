"""The rules that compare a client's payment details with the invoice (no model, no I/O)."""
from datetime import date

import pytest

from src.domain import payment_proof as rules
from src.domain.invoice import build_invoice_storage_id

TODAY = date(2026, 12, 26)
INVOICE = {"id": build_invoice_storage_id("u1", "INV-7"), "invoice_amount": 1200.0, "amount_paid": 0}
RECEIPT = "Payment receipt\nInvoice INV-7\nPaid $1,200.00 on 2026-12-20\nTransaction ID TXN-88213\nThank you"
CLAIM = {"status": "completed", "amount": 1200, "currency": "USD", "paid_on": "2026-12-20",
         "reference": "TXN-88213", "invoice_number": "INV-7", "quote": "Paid $1,200.00 on 2026-12-20"}


def assess(raw=None, *, text=RECEIPT, invoice=INVOICE, email=False, **extra):
    claim = rules.grounded_claim({**CLAIM, **(raw or {})}, text, "INV-7")
    verdict, checks = rules.assess(
        claim, invoice, email=text if email else "", documents=[] if email else [text],
        **{"unreadable": 0, "used_before": None, "today": TODAY, **extra})
    return verdict, {c["id"]: c["result"] for c in checks}


def test_a_receipt_for_the_exact_balance_matches():
    verdict, checks = assess()
    assert verdict == rules.MATCHES
    assert set(checks.values()) == {"ok"}


def test_payment_details_in_the_email_alone_can_match():
    text = "Hi, we transferred 1200 USD today. Transaction ID: 88-213-XY."
    verdict, _ = assess({"reference": "88213XY", "invoice_number": None, "quote": "we transferred 1200 USD today",
                         "paid_on": None}, text=text, email=True)
    assert verdict == rules.MATCHES


@pytest.mark.parametrize("change, text, expected, failing", [
    ({"amount": 500}, RECEIPT.replace("1,200.00", "500.00"), rules.PARTIAL, None),
    ({"amount": 5000}, RECEIPT.replace("1,200.00", "5,000.00"), rules.MISMATCH, "amount"),
    ({"currency": "INR"}, RECEIPT, rules.MISMATCH, "amount"),
    ({"invoice_number": "INV-9"}, RECEIPT.replace("INV-7", "INV-9"), rules.MISMATCH, "invoice"),
    ({"paid_on": "2027-01-15"}, RECEIPT, rules.MISMATCH, "date"),
    ({"amount": None}, RECEIPT, rules.UNCLEAR, None),
    ({"quote": "The bank confirms it cleared"}, RECEIPT, rules.UNCLEAR, None),
    ({"reference": None, "invoice_number": None}, "Paid $1,200.00 on 2026-12-20", rules.UNCLEAR, None),
])
def test_anything_missing_or_different_is_not_a_match(change, text, expected, failing):
    quote = change.get("quote") or next(line for line in text.splitlines() if line.startswith("Paid"))
    verdict, checks = assess({**change, "quote": quote}, text=text)
    assert verdict == expected
    assert [name for name, result in checks.items() if result == "problem"] == ([failing] if failing else [])


def test_the_balance_counts_not_the_total():
    invoice = {**INVOICE, "amount_paid": 700}
    assert assess(invoice=invoice)[0] == rules.MISMATCH
    text = RECEIPT.replace("1,200.00", "500.00")
    assert assess({"amount": 500, "quote": "Paid $500.00"}, text=text, invoice=invoice)[0] == rules.MATCHES


def test_the_model_cannot_report_what_is_not_written():
    claim = rules.grounded_claim({**CLAIM, "amount": 9999, "reference": "MADE-UP-1", "invoice_number": "INV-1"},
                                 RECEIPT, "INV-7")
    assert (claim.amount, claim.reference, claim.invoice_number) == (None, None, None)


@pytest.mark.parametrize("raw", [
    {"status": "paid!!"}, {"amount": float("inf")}, {"amount": True}, {"amount": -5}, {"amount": "1200"},
    {"paid_on": "yesterday"}, {"reference": 5}, {"quote": ["x"]}, {},
])
def test_malformed_model_answers_are_dropped(raw):
    claim = rules.grounded_claim(raw, RECEIPT, "INV-7")
    assert claim.amount is None and claim.reference is None and claim.quote is None and claim.paid_on is None


def test_the_invoice_number_is_not_a_transaction_reference():
    assert rules.grounded_claim({**CLAIM, "reference": "INV-7"}, RECEIPT + " INV-7", "INV-7").reference is None


@pytest.mark.parametrize("text", ["1200", "$1,200.00", "1.200,00 USD", "1 200,00", "1'200.00", "USD 1200.", "1\u00a0200"])
def test_amounts_are_found_in_any_usual_format(text):
    assert rules.states_amount(f"Paid {text} today", 1200)


@pytest.mark.parametrize("text", ["12000", "1200.50", "120", "11200", "1,200,000"])
def test_similar_amounts_are_not_the_amount(text):
    assert not rules.states_amount(f"Paid {text} today", 1200)


def test_indian_digit_grouping():
    assert rules.states_amount("Paid 1,20,000.00", 120000)


@pytest.mark.parametrize("text, number, found", [
    ("Invoice INV-7 paid", "INV-7", True), ("invoice inv 7", "INV-7", True), ("INV-70", "INV-7", False),
    ("Invoice 12", "12", True), ("Paid 12 days ago", "12", False), ("Invoice no. 12", "12", True), ("x", "#", False),
])
def test_invoice_numbers_match_as_whole_words(text, number, found):
    assert rules.names_invoice(text, number) is found


REMINDER = "Please pay $1,200.00 for invoice INV-7."


@pytest.mark.parametrize("body, kept", [
    (f"We paid it.\n\nOn Mon, 21 Dec 2026 at 10:00, Dana\n<d@x.test> wrote:\n> {REMINDER}", "We paid it."),
    (f"We paid it.\n\nOn Mon, Dana wrote:\n\n{REMINDER}", "We paid it."),
    (f"We paid it.\n-----Original Message-----\n{REMINDER}", "We paid it."),
    (f"We paid it.\nFrom: Dana\nSent: Monday\n{REMINDER}", "We paid it."),
])
def test_our_own_quoted_reminder_is_not_the_clients_words(body, kept):
    assert rules.own_words(body) == kept


def test_a_reply_written_under_the_quote_is_kept():
    assert "TXN-1" in rules.own_words(f"On Mon, Dana wrote:\n> {REMINDER}\n\nPaid, ref TXN-1")
    assert "1,200" not in rules.own_words(f"On Mon, Dana wrote:\n> {REMINDER}\n\nPaid, ref TXN-1")


def test_a_reused_receipt_is_a_problem():
    earlier = {"invoice_id": build_invoice_storage_id("u1", "INV-3"), "reference_key": "TXN88213", "files": []}
    assert rules.earlier_use([earlier], "TXN88213", set()) is earlier
    assert rules.earlier_use([{**earlier, "files": [{"sha256": "a"}]}], "", {"a"})
    assert rules.earlier_use([{**earlier, "reference_key": None}], "", set()) is None
    verdict, checks = assess(used_before=earlier)
    assert verdict == rules.MISMATCH and checks["reused"] == "problem"
