"""When a client's promise to pay counts as missed."""
from datetime import date

from src.domain.invoice import compute_balance, parse_follow_up_date

FOLLOW_UP_TOOL = "draft_missed_promise_followup"
# How far back the daily check looks. It bounds each run, and lets a promise
# still get its follow-up after days when something else was waiting for approval.
LOOKBACK_DAYS = 30


def days_past_promise(follow_up_date, today: date) -> int | None:
    """Days since the promised YYYY-MM-DD date (negative before it), or None if it isn't a date."""
    promised = parse_follow_up_date(follow_up_date)
    return (today - date.fromisoformat(promised)).days if promised else None


def needs_follow_up(invoice: dict, today: date) -> bool:
    """The client promised to pay by a date that is over, and money is still owed."""
    days = days_past_promise(invoice.get("follow_up_date"), today)
    return (
        invoice.get("status") == "pending"
        and days is not None
        and 1 <= days <= LOOKBACK_DAYS
        and compute_balance(invoice.get("invoice_amount"), invoice.get("amount_paid")) > 0
    )
