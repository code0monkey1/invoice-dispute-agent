"""Policy over saved invoice communications."""
from collections.abc import Iterable, Mapping
from datetime import datetime, timedelta, timezone

DUPLICATE_SEND_WINDOW = timedelta(minutes=30)


def _parse_time(value) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def sent_since(last_delivery: Mapping | None, drafted_at: str | None) -> bool:
    """Whether this kind of email went out after its draft was put up for approval.

    True when an approval sent the email but the chat couldn't be saved
    afterwards, so the same draft is still waiting.
    """
    sent, drafted = _parse_time((last_delivery or {}).get("timestamp")), _parse_time(drafted_at)
    return sent is not None and drafted is not None and sent > drafted


def was_sent_recently(
    communications: Iterable[Mapping],
    subject: str,
    body: str,
    *,
    now: datetime | None = None,
) -> bool:
    """Return whether the exact email has a recent successful outbound record."""
    cutoff = (now or datetime.now(timezone.utc)) - DUPLICATE_SEND_WINDOW
    for entry in communications:
        if entry.get("direction") != "outbound" or entry.get("subject") != subject or entry.get("content") != body:
            continue
        sent_at = _parse_time(entry.get("timestamp"))
        if sent_at and sent_at >= cutoff:
            return True
    return False
