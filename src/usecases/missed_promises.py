"""Put a follow-up email up for approval when a client misses the date they promised to pay by.

Runs once a day (jobs/missed_promises.py). It never sends anything: it leaves
the same approval card as any other draft, and the owner decides.
"""
import logging
from collections import Counter
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from src.domain.dates import long_date
from src.domain.invoice import invoice_state
from src.domain.promises import FOLLOW_UP_TOOL, LOOKBACK_DAYS, needs_follow_up
from src.ports import AgentSession, InvoiceStore

logger = logging.getLogger("invoicechaser")


class MissedPromiseUseCases:
    """*context_for(invoice)* returns the sender context an agent run needs."""

    def __init__(self, invoices: InvoiceStore, sessions: AgentSession, context_for: Callable[[dict], Any]):
        self._invoices = invoices
        self._sessions = sessions
        self._context_for = context_for

    def prepare_follow_ups(self, today: date) -> dict[str, int]:
        """Prepare one draft per missed date. Returns how many invoices had each outcome.

        An invoice that fails, or already has something waiting, is tried again on the next run.
        """
        outcomes: Counter[str] = Counter()
        since = (today - timedelta(days=LOOKBACK_DAYS)).isoformat()
        for invoice in self._invoices.get_promises_between(since, today.isoformat()):
            if not needs_follow_up(invoice, today):
                continue
            try:
                outcomes[self._prepare(invoice)] += 1
            except Exception:
                logger.exception("Could not prepare a missed-promise follow-up for invoice %s", invoice["id"])
                outcomes["failed"] += 1
        return dict(outcomes)

    def _prepare(self, invoice: dict) -> str:
        promised = invoice["follow_up_date"]
        state = invoice_state(invoice)
        return self._sessions.propose(
            invoice["id"],
            state,
            tool=FOLLOW_UP_TOOL,
            args={"promised_date": promised},
            # One id per promised date: a repeated run finds it and stops, and a new date gets a new draft.
            proposal_id=f"{FOLLOW_UP_TOOL}-{promised}",
            note=(
                f"{state['client_name'] or 'The client'} promised to pay by "
                f"{long_date(date.fromisoformat(promised))}, and this invoice is still unpaid. "
                "I've prepared a follow-up email for you to review. Nothing is sent until you approve it."
            ),
            context=self._context_for(invoice),
        )
