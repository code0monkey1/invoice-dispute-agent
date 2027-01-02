"""The emails the agent drafts, in one place.

The approval card and draft tools share wording. Their historical amount
formatting and balance interpretation remain distinct. Card wording is pinned
in tests/test_policy_golden.py.

*sender* is anything with freelancer_name, freelancer_email, business_name and
default_payment_terms (src.state.FreelancerContext in the app).
"""
import re
from datetime import date
from typing import Protocol

from src.domain.dates import long_date, utc_today
from src.domain.invoice import compute_balance
from src.domain.promises import days_past_promise

# The drafts the model can ask for. The daily check's missed_promise_draft is separate.
DRAFT_TOOLS = (
    "draft_invoice_delivery_email",
    "draft_polite_reminder",
    "draft_formal_demand_letter",
    "draft_final_notice",
    "draft_payment_date_confirmation",
)

_PLACEHOLDER = re.compile(r"\[([^\[\]\n]{1,40})\](?!\()")  # not a [link](url)
_PLACEHOLDER_WORDS = re.compile(
    r"\b(your|client|recipient|name|company|business|phone|number|website|address|"
    r"title|position|contact|email|signature)\b", re.IGNORECASE)


class Sender(Protocol):
    freelancer_name: str
    freelancer_email: str
    business_name: str
    default_payment_terms: str


def _same_name(business_name: str, freelancer_name: str) -> bool:
    return business_name.strip().lower() == freelancer_name.strip().lower()


def sign_off(sender: Sender, *, with_email: bool = True) -> str:
    """The sender's name, business and email, one per line.

    Freelancers often trade under their own name; it is then written once.
    """
    lines = [sender.freelancer_name]
    if sender.business_name.strip() and not _same_name(sender.business_name, sender.freelancer_name):
        lines.append(sender.business_name)
    if with_email:
        lines.append(sender.freelancer_email)
    return "\n".join(lines)


def fill_placeholders(text: str, *, client_name: str, freelancer_name: str,
                      business_name: str, freelancer_email: str) -> str:
    """Replace template placeholders like [Client Name] in an LLM-written email.

    Known ones get the stored value; any other placeholder is removed so it is
    never sent to a client. Lines left empty by a removal are dropped.
    """
    business = "" if _same_name(business_name, freelancer_name) else business_name
    known = {
        "client": client_name, "client name": client_name, "recipient name": client_name,
        "name": freelancer_name, "your name": freelancer_name, "sender name": freelancer_name,
        "your full name": freelancer_name,
        "company name": business, "your company name": business, "your company": business,
        "business name": business, "your business name": business, "your business": business,
        "your email": freelancer_email, "your email address": freelancer_email,
        "email": freelancer_email, "contact information": freelancer_email,
        "your contact information": freelancer_email, "your contact info": freelancer_email,
    }

    def replace(match: re.Match) -> str:
        key = " ".join(match.group(1).lower().replace("’", "'").replace("client's", "client").split())
        if key in known:
            return known[key]
        return "" if _PLACEHOLDER_WORDS.search(key) else match.group(0)

    lines = []
    for line in text.split("\n"):
        filled = _PLACEHOLDER.sub(replace, line)
        if filled.strip() or not _PLACEHOLDER.search(line):
            lines.append(filled.rstrip() if filled != line else line)
    return "\n".join(lines).strip()


def fill_draft_from_context(text: str, state: dict, sender: Sender) -> str:
    return fill_placeholders(
        text,
        client_name=state.get("client_name") or "there",
        freelancer_name=sender.freelancer_name,
        business_name=sender.business_name,
        freelancer_email=sender.freelancer_email,
    )


def invoice_delivery_draft(state: dict, sender: Sender) -> str:
    """Use stored facts for the base draft; the approval card remains editable."""
    total = float(state.get('invoice_amount', 0) or 0)
    paid = float(state.get('amount_paid', 0) or 0)
    balance = max(0, total - paid)
    draft = (
        f"Subject: Invoice #{state.get('invoice_id', 'N/A')} from {sender.business_name}\n\n"
        f"Hi {state.get('client_name') or 'there'},\n\n"
        f"Here are the details for Invoice #{state.get('invoice_id', 'N/A')}. "
        f"The invoice total is ${total:,.2f}, the amount already paid is ${paid:,.2f}, "
        f"and the remaining balance due is ${balance:,.2f}.\n\n"
        "Please review these details and let me know if you have any questions.\n\n"
        f"Best regards,\n{sign_off(sender)}"
    )
    return fill_draft_from_context(draft, state, sender)


_DAYS_PAST_PROMISE = re.compile(r"That date passed \d+ days? ago")


def _days_past_promise_text(days: int) -> str:
    return f"That date passed {days} {'day' if days == 1 else 'days'} ago"


def missed_promise_draft(state: dict, sender: Sender, today: date | None = None) -> str:
    """Raises ValueError unless the promised date is over."""
    days = days_past_promise(state.get("follow_up_date"), today or utc_today())
    if days is None or days < 1:
        raise ValueError("No missed promise to follow up on")
    invoice_id = state.get("invoice_id", "N/A")
    balance = compute_balance(state.get("invoice_amount", 0), state.get("amount_paid", 0))
    promised = long_date(date.fromisoformat(state["follow_up_date"]))
    return (
        f"Subject: Payment Follow-up - Invoice #{invoice_id}\n\n"
        f"Hi {state.get('client_name') or 'there'},\n\n"
        f"You let me know that Invoice #{invoice_id} would be paid by {promised}. "
        f"{_days_past_promise_text(days)}, and I haven't received the payment yet.\n\n"
        f"The remaining balance is ${balance:,.2f}. Please send the payment as soon as you can, "
        f"or reply with the date I can expect it.\n\n"
        f"If you've already paid, thank you, and please disregard this message.\n\n"
        f"Best regards,\n{sign_off(sender)}"
    )


def with_current_days_past_promise(draft: str, follow_up_date, today: date | None = None) -> str:
    """Correct the day count in an approved follow-up: approval can come days after the draft was shown.

    Only the template's own sentence is touched, so the owner's edits are kept.
    """
    days = days_past_promise(follow_up_date, today or utc_today())
    if days is None or days < 1:
        return draft
    return _DAYS_PAST_PROMISE.sub(_days_past_promise_text(days), draft)


def render_draft(tool_name: str, state: dict, sender: Sender, *, tool_result: bool = False) -> str:
    """The email *tool_name* drafts for this invoice state, or '' for a tool that drafts none.

    Raises if the state can't be formatted (an amount that isn't a number).
    """
    legacy_tool = tool_result and tool_name in DRAFT_TOOLS[1:4]
    money_format = ".2f" if legacy_tool else ",.2f"
    client_name = state["client_name"] if legacy_tool else state.get("client_name", "Client")
    invoice_id = state["invoice_id"] if legacy_tool else state.get("invoice_id", "N/A")
    invoice_amount = float(state.get("invoice_amount", 0) or 0)
    amount_paid = float(state.get("amount_paid", 0) or 0)
    balance_due = compute_balance(invoice_amount, amount_paid)
    if legacy_tool:
        balance_due = max(0, float(state.get("balance_due", invoice_amount - amount_paid) or 0))
    elif "balance_due" in state:
        balance_due = float(state.get("balance_due", balance_due) or balance_due)
    days_overdue = state["days_overdue"] if legacy_tool and tool_name != "draft_final_notice" else state.get("days_overdue", 0)
    jurisdiction = state["jurisdiction"] if legacy_tool and tool_name == "draft_final_notice" else state.get("jurisdiction", "")

    if tool_name == "draft_invoice_delivery_email":
        return invoice_delivery_draft(state, sender)
    if tool_name == "draft_missed_promise_followup":
        return missed_promise_draft(state, sender)
    if tool_name == "draft_payment_date_confirmation":
        if not state.get("follow_up_date"):
            return ""
        return (
            f"Subject: Payment date for Invoice #{invoice_id}\n\n"
            f"Hi {client_name},\n\n"
            f"Thank you for getting back to me about Invoice #{invoice_id}. "
            f"I've noted that you'll pay the remaining balance of ${balance_due:,.2f} "
            f"by {long_date(state['follow_up_date'])}.\n\n"
            f"If anything changes before then, please let me know.\n\n"
            f"Best regards,\n"
            f"{sign_off(sender)}"
        )
    # An invoice can be chased before it is due; never tell the client it is late.
    due_soon = f"which is due on {long_date(state['due_date'])}" if state.get("due_date") and days_overdue <= 0 else None
    if tool_name == "draft_polite_reminder":
        return (
            f"Subject: Friendly Reminder - Invoice #{invoice_id} Payment\n\n"
            f"Hi {client_name},\n\n"
            f"I hope this message finds you well. I wanted to kindly follow up on "
            f"Invoice #{invoice_id}. The original invoice total was ${invoice_amount:{money_format}}, "
            f"and the remaining balance is ${balance_due:{money_format}}, "
            f"{due_soon or f'which was due {days_overdue} days ago'}.\n\n"
            f"I understand things can get busy, and I'd appreciate it if you could "
            f"let me know the status of this payment at your earliest convenience.\n\n"
            f"If you've already sent the payment, please disregard this message.\n\n"
            f"Best regards,\n"
            f"{sign_off(sender)}"
        )
    if tool_name == "draft_formal_demand_letter":
        return (
            f"Subject: FORMAL DEMAND - Overdue Invoice #{invoice_id}\n\n"
            f"Dear {client_name},\n\n"
            f"This letter constitutes a formal demand for payment of Invoice "
            f"#{invoice_id}. The original invoice amount was ${invoice_amount:{money_format}}; "
            f"the remaining unpaid balance is ${balance_due:{money_format}}, "
            f"{due_soon or f'which is now {days_overdue} days past due'}.\n\n"
            f"Per our agreed payment terms ({sender.default_payment_terms}), this invoice "
            f"was due for immediate payment.\n\n"
            f"Total amount now due: ${balance_due:{money_format}}\n\n"
            f"Please remit payment within 7 business days of receipt of this notice "
            f"to avoid further action.\n\n"
            f"This letter serves as formal documentation of this outstanding debt.\n\n"
            f"Sincerely,\n"
            f"{sign_off(sender, with_email=False)}"
        )
    if tool_name == "draft_final_notice":
        return (
            f"Subject: FINAL NOTICE BEFORE LEGAL ACTION - Invoice #{invoice_id}\n\n"
            f"Dear {client_name},\n\n"
            f"NOTICE: This is a final demand for payment before legal proceedings "
            f"are initiated in {jurisdiction}.\n\n"
            f"Despite previous communications, Invoice #{invoice_id} remains unpaid.\n\n"
            f"Original amount: ${invoice_amount:{money_format}}\n"
            f"Amount paid: ${amount_paid:{money_format}}\n"
            f"TOTAL DUE: ${balance_due:{money_format}}\n\n"
            f"If full payment is not received within 10 business days of this notice, "
            f"I will file a claim in small claims court in {jurisdiction}. "
            f"You may also be liable for court filing fees and additional costs.\n\n"
            f"This letter serves as evidence of attempted resolution prior to legal action.\n\n"
            f"All prior correspondence regarding this matter has been documented.\n\n"
            f"{sign_off(sender)}"
        )
    return ""
