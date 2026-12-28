"""Reading an invoice's conversation: history, a summary-first overview, summaries.

Conversation reads preserve two rules:
- reading history never syncs over a waiting interrupt, because any state
  write empties it (src/adapters/agent_session.py: read_before_sync);
- a settled invoice shows no approval card.
Turning messages and cards into JSON is the router's job.
"""
import logging
from dataclasses import dataclass
from typing import Any

from src.domain.invoice import invoice_state
from src.domain.reply_review import current_withdrawal
from src.ports import AgentSession, CommunicationLog, ConversationStoreUnavailable, ConversationSummaries

logger = logging.getLogger("invoicechaser")

SUMMARY_METADATA = ("source_version", "generated_at", "status", "is_stale")


@dataclass(frozen=True)
class History:
    persisted_state: dict  # the saved invoice, as agent state
    state: dict | None     # the agent's state values; None when there is no conversation to show
    pending: Any | None    # the approval waiting for the user, if it should be shown


@dataclass(frozen=True)
class Overview:
    state: dict
    pending: Any | None
    has_history: bool
    has_outbound: bool
    communication_log: list[dict]  # recent emails, headers only
    chat_available: bool = True    # False: the chat and any waiting approval can't be read right now
    draft_notice: str | None = None  # a waiting action was withdrawn because the client replied


def _settled(invoice: dict) -> bool:
    return invoice.get("status") == "paid"


class ConversationUseCases:
    def __init__(self, sessions: AgentSession, communications: CommunicationLog, summaries: ConversationSummaries):
        self._sessions = sessions
        self._communications = communications
        self._summaries = summaries

    def history(self, invoice: dict) -> History:
        persisted = invoice_state(invoice)
        try:
            read = self._sessions.read_before_sync(invoice["id"], persisted, preserve_pending=True)
        except ConversationStoreUnavailable:
            raise  # an empty history would look like a lost conversation
        except Exception:
            return History(persisted, None, None)
        if read.sync_error is not None:
            logger.error("Failed to sync agent state for invoice %s: %s", invoice["id"], read.sync_error)
        snapshot = read.snapshot
        if not snapshot or not snapshot.values:
            return History(persisted, None, None)
        pending = None if persisted.get("status") == "paid" else read.pending
        return History(persisted, snapshot.values, pending)

    def overview(self, invoice: dict) -> Overview:
        """Invoice and approval metadata for summary-first pages; no message bodies.

        The invoice, its summary and the email log are saved apart from the
        chat, so they still show when the chat can't be read.
        """
        chat_available = True
        try:
            snapshot = self._sessions.get_state(invoice["id"])
        except ConversationStoreUnavailable:
            snapshot, chat_available = None, False
        values = getattr(snapshot, "values", None) or {}
        pending = self._sessions.pending_from_snapshot(snapshot)
        log = self._communications.get_communication_log(invoice["id"])
        return Overview(
            state={**invoice_state(invoice), "communication_history": []},
            pending=None if _settled(invoice) else pending,
            has_history=not chat_available or bool(values.get("messages")) or bool(log["entries"]),
            has_outbound=log["has_outbound"],
            communication_log=log["entries"],
            chat_available=chat_available,
            draft_notice=None if _settled(invoice) else current_withdrawal(log["entries"]),
        )

    def communications(self, invoice_id: str) -> list[dict]:
        return self._communications.get_summary_communications(invoice_id)

    def summary(self, invoice_id: str) -> dict:
        return self._summaries.read(invoice_id)

    def refresh_summary(self, invoice_id: str) -> dict:
        return self._summaries.refresh(invoice_id)

    def summary_fields(self, invoice_id: str) -> dict:
        """The summary as the history response carries it."""
        result = self._summaries.read(invoice_id)
        return {"summary": result["summary"], "summary_metadata": {key: result[key] for key in SUMMARY_METADATA}}
