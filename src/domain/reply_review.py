"""Policy for a client reply that arrives while an action waits for approval.

A model compares the reply with the waiting action and answers with one of
these words (src/services/reply_review.py). Only the words in OUTDATED withdraw
the action. Anything else keeps it, so doubt never costs the owner a draft.
What the owner is told is fixed text chosen by the word, never the model's or
the client's own.
"""
from collections.abc import Mapping, Sequence

KEEP = "KEEP"
UNSURE = "UNSURE"

OUTDATED = {
    "PAID": "the client says they have paid",
    "PART_PAID": "the client says they have paid part of it",
    "PROMISED": "the client said when they will pay",
    "DISPUTED": "the client disputes the invoice",
    "ASKED": "the client asked for something it doesn't answer",
}
VERDICTS = (KEEP, *OUTDATED, UNSURE)

WITHDRAWN_EVENT = "draft_withdrawn"  # the type of the communication log entry


def parse_verdict(text: str | None) -> str:
    """The model's one-word answer. Extra words or an unknown word mean UNSURE."""
    word = (text or "").strip().strip("\"'`*.").upper()
    return word if word in VERDICTS else UNSURE


def is_outdated(verdict: str) -> bool:
    return verdict in OUTDATED


def withdrawn_note(verdict: str, label: str, *, is_email: bool) -> str:
    what = f"Your {label} draft" if is_email else f'The "{label}" step waiting for you'
    return f"{what} was withdrawn because {OUTDATED[verdict]}."


def current_withdrawal(log: Sequence[Mapping]) -> str | None:
    """The note to show on the invoice page: only while the withdrawal is the latest event."""
    latest = log[-1] if log else {}
    return latest.get("subject") if latest.get("type") == WITHDRAWN_EVENT else None
