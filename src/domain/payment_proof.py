"""Rules for payment details a client sends: in an email, or in a PDF attached to it.

A model only reads the text (src/services/payment_proof_reader.py) and answers
with a claim: status, amount, currency, date, reference, invoice number and a
quote. Everything it says is checked here against the text itself and the saved
invoice, so neither the model nor words hidden in a PDF decide the result.

The result is evidence for the owner, never a payment. It says what the client's
email or PDF shows; nobody but the owner can say that the money arrived.
"""
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from src.domain.invoice import compute_balance, parse_public_invoice_id

MAX_PDFS = 3
MAX_PDF_BYTES = 10 * 1024 * 1024
MAX_EMAIL_CHARS = 4000

COMPLETED = "completed"
CLAIM_STATUSES = (COMPLETED, "scheduled", "failed", "none")

# Verdicts, as stored and shown on the invoice page.
MATCHES = "matches"        # everything needed is there and agrees with the invoice
PARTIAL = "partial"        # a payment smaller than the balance
UNCLEAR = "unclear"        # says it was paid, but something needed is missing
MISMATCH = "mismatch"      # something disagrees with the invoice
UNREADABLE = "unreadable"  # a PDF that couldn't be read or checked

# The owner's decision: settled the invoice, recorded a part payment, said it isn't
# a payment, or settled and later undid it.
WAITING, ACCEPTED, RECORDED, DISMISSED, UNDONE = "waiting", "accepted", "recorded", "dismissed", "undone"

_CENT = 0.005
_DOLLARS = {"", "USD", "US$", "$", "US DOLLAR", "US DOLLARS", "DOLLARS"}
_PAYMENT_WORDS = re.compile(
    r"\b(paid|payments?|payed|transfer(?:red)?|transactions?|txn|remit(?:ted|tance)?|receipts?|wired?|deposit(?:ed)?"
    r"|sent|settled|cleared|proof|utr|upi|neft|imps|rtgs|ach|swift|iban|cheque|check)\b", re.IGNORECASE)
_QUOTE_START = re.compile(
    r"^[ \t]*(?:On\b[\s\S]{0,300}?\bwrote:|-{2,}\s*(?:Original|Forwarded) Message\s*-{2,}|_{10,}"
    r"|From:[^\n]+\n\s*(?:Sent|Date|To):)",
    re.IGNORECASE | re.MULTILINE)
_NUMBER = re.compile(r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?(?!\d)|\d[\d.,'’]*")


@dataclass(frozen=True)
class Claim:
    """What the email and PDFs say, limited to what can be found in them."""
    status: str = "none"
    amount: float | None = None
    currency: str = ""
    paid_on: str | None = None
    reference: str | None = None
    invoice_number: str | None = None
    quote: str | None = None


def mentions_payment(text: str) -> bool:
    """Cheap test before a model call: a plain "thanks" isn't worth one."""
    return bool(_PAYMENT_WORDS.search(text or ""))


def own_words(body: str) -> str:
    """The client's new text, without the earlier emails quoted under it.

    Our own reminders name the amount and the invoice, so a quoted one would
    look like proof of exactly the right payment.
    """
    text = (body or "").replace("\r\n", "\n")
    while start := _QUOTE_START.search(text):
        # Lines marked with ">" are dropped below, and the reply may continue under them.
        marked = text[start.end():].lstrip().startswith(">")
        text = text[:start.start()] + (text[start.end():] if marked else "")
    lines = [line for line in text.split("\n") if not line.lstrip().startswith(">")]
    return "\n".join(lines).strip()[:MAX_EMAIL_CHARS]


def _number(token: str) -> float | None:
    token = re.sub(r"[ \u00a0\u202f'’]", "", token).strip(".,")
    last = max(token.rfind("."), token.rfind(","))
    if last >= 0:
        separators = {c for c in token if c in ".,"}
        decimals = len(token) - last - 1
        is_decimal = len(separators) == 2 or (token.count(token[last]) == 1 and decimals in (1, 2))
        whole, fraction = (token[:last], token[last + 1:]) if is_decimal else (token, "")
        token = re.sub(r"[.,]", "", whole) + (f".{fraction}" if fraction else "")
    try:
        return float(token)
    except ValueError:
        return None


def states_amount(text: str, amount: float) -> bool:
    """Whether *amount* is written in *text*, in any usual number format."""
    for token in _NUMBER.findall(text):
        # "Ref 88 200" may be two numbers, so spaced groups are also tried apart.
        for candidate in (token, *token.split()):
            value = _number(candidate)
            if value is not None and abs(value - amount) < _CENT:
                return True
    return False


def _squash(text: str) -> str:
    return " ".join((text or "").split()).casefold()


def reference_key(value: str | None) -> str:
    """A transaction reference without spacing, punctuation or case."""
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def names_invoice(text: str, number: str) -> bool:
    """Whether *text* names this invoice number, as a whole word."""
    parts = [re.escape(p) for p in re.split(r"[\s._/#-]+", number or "") if p]
    if not parts:
        return False
    pattern = r"[\s._/#-]*".join(parts)
    if len(reference_key(number)) < 4:  # "12" is everywhere; "Invoice 12" isn't
        pattern = r"inv(?:oice)?\s*(?:number|no\.?|id)?[\s:#.-]*" + pattern
    return re.search(rf"(?<![A-Za-z0-9]){pattern}(?![A-Za-z0-9])", text or "", re.IGNORECASE) is not None


def _short(value, limit: int) -> str | None:
    text = " ".join(value.split())[:limit] if isinstance(value, str) else ""
    return text or None


def grounded_claim(raw: Mapping, text: str, public_number: str) -> Claim:
    """The model's answer, keeping only what is really written in *text*."""
    status = raw.get("status")
    amount = raw.get("amount")
    usable = isinstance(amount, (int, float)) and not isinstance(amount, bool) and math.isfinite(amount) and amount > 0
    reference = _short(raw.get("reference"), 80)
    key = reference_key(reference)
    if len(key) < 4 or key not in reference_key(text) or key == reference_key(public_number):
        reference = None
    number = _short(raw.get("invoice_number"), 80)
    quote = _short(raw.get("quote"), 300)
    try:
        paid_on = date.fromisoformat(str(raw.get("paid_on") or "")[:10]).isoformat()
    except ValueError:
        paid_on = None
    return Claim(
        status=status if status in CLAIM_STATUSES else "none",
        amount=round(float(amount), 2) if usable and states_amount(text, amount) else None,
        currency=(_short(raw.get("currency"), 12) or "").upper(),
        paid_on=paid_on,
        reference=reference,
        invoice_number=number if number and names_invoice(text, number) else None,
        quote=quote if quote and _squash(quote) in _squash(text) else None,
    )


def earlier_use(earlier: Iterable[Mapping], key: str, hashes: set[str]) -> Mapping | None:
    """An earlier proof with the same transaction reference or the same PDF."""
    for row in earlier:
        same_file = hashes & {f.get("sha256") for f in row.get("files") or [] if f.get("sha256")}
        if (key and key == row.get("reference_key")) or same_file:
            return row
    return None


def _money(amount: float) -> str:
    return f"${amount:,.2f}"


def _check(name: str, result: str, text: str) -> dict:
    return {"id": name, "result": result, "text": text}


def _amount_check(claim: Claim, balance: float, total: float) -> dict:
    if claim.currency not in _DOLLARS:
        return _check("amount", "problem", f"The payment is in {claim.currency}. Invoices here are in dollars, "
                                           "so compare the amount yourself.")
    if claim.amount is None:
        return _check("amount", "missing", f"No amount is stated. {_money(balance)} is owed.")
    if abs(claim.amount - balance) < _CENT:
        return _check("amount", "ok", f"The amount, {_money(claim.amount)}, is exactly what is owed.")
    if claim.amount < balance:
        return _check("amount", "missing", f"The amount is {_money(claim.amount)}, which is "
                                           f"{_money(balance - claim.amount)} less than what is owed.")
    if abs(claim.amount - total) < _CENT:
        return _check("amount", "problem", f"The amount, {_money(claim.amount)}, is the invoice total, "
                                           f"but only {_money(balance)} is still owed.")
    return _check("amount", "problem", f"The amount is {_money(claim.amount)}, but {_money(balance)} is owed.")


def assess(claim: Claim, invoice: Mapping, *, email: str, documents: Sequence[str], unreadable: int,
           used_before: Mapping | None, today: date) -> tuple[str, list[dict]]:
    """Compare a completed-payment claim with the invoice. Returns (verdict, checks)."""
    number = parse_public_invoice_id(invoice["id"])
    total = float(invoice.get("invoice_amount") or 0)
    balance = compute_balance(total, invoice.get("amount_paid") or 0)
    text = "\n".join([email, *documents])

    checks = [
        _check("payment", "ok", f"It says the payment was made: “{claim.quote}”") if claim.quote
        else _check("payment", "missing", "No exact wording was found that says the payment was made."),
        _amount_check(claim, balance, total),
    ]

    named = names_invoice(text, number)
    if named:
        checks.append(_check("invoice", "ok", f"It names invoice {number}."))
    elif claim.invoice_number:
        checks.append(_check("invoice", "problem", f"It names invoice {claim.invoice_number}, not {number}."))
    elif documents:
        checks.append(_check("invoice", "missing", "It doesn't name an invoice number."))
    else:
        checks.append(_check("invoice", "ok", f"It was sent in reply to your email about invoice {number}."))

    checks.append(_check("reference", "ok", f"Transaction reference: {claim.reference}.") if claim.reference
                  else _check("reference", "missing", "No transaction reference is given."))

    if claim.paid_on:
        # A day's grace: the client's calendar can be ahead of the server's.
        future = date.fromisoformat(claim.paid_on) > today + timedelta(days=1)
        checks.append(_check("date", "problem", f"The payment date, {claim.paid_on}, is in the future.") if future
                      else _check("date", "ok", f"Paid on {claim.paid_on}."))
    else:
        checks.append(_check("date", "missing", "No payment date is given."))

    if used_before is not None:
        other = parse_public_invoice_id(used_before["invoice_id"])
        where = "earlier for this invoice" if used_before["invoice_id"] == invoice["id"] else f"for invoice {other}"
        checks.append(_check("reused", "problem", f"The same payment details were already sent {where}."))
    if unreadable:
        checks.append(_check("file", "missing", "A PDF in this email couldn't be read. Open it to check it yourself."))

    if any(c["result"] == "problem" for c in checks):
        return MISMATCH, checks
    if claim.amount is not None and claim.amount < balance - _CENT:
        return PARTIAL, checks
    if claim.quote and claim.amount is not None and (named or claim.reference):
        return MATCHES, checks
    return UNCLEAR, checks


def outdates_waiting_action(verdict: str) -> bool:
    """Whether the evidence makes an action waiting for approval, such as a reminder, outdated.

    Only a payment that fits the invoice does. If it is unclear or doesn't match,
    the owner sees the waiting action and the evidence together.
    """
    return verdict in (MATCHES, PARTIAL)


def unreadable_check() -> list[dict]:
    return [_check("file", "missing", "The PDF couldn't be read automatically, for example because it is a scan "
                                      "or has a password. Open it to check it yourself.")]
