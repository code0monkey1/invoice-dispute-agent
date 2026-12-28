"""Asks a model whether a client's reply makes the waiting action outdated.

One call with no tools and no access to the conversation: the reply is
untrusted, and the only thing this can return is a word from a fixed list
(src/domain/reply_review.py). A failed or slow call means UNSURE, which keeps
the action waiting.
"""
import json
import logging
import os
from pathlib import Path

from src.domain.reply_review import UNSURE, parse_verdict
from src.models import ask_model

logger = logging.getLogger("invoicechaser")

DEFAULT_MODEL = "openai/gpt-oss-20b"
MODEL_TIMEOUT_SECONDS = 8
INVOICE_FIELDS = ("client_name", "invoice_amount", "amount_paid", "status", "days_overdue", "follow_up_date")
PROMPT_FILE = Path(__file__).resolve().parents[1] / "prompts" / "v1" / "reply_review.txt"


def review_payload(invoice: dict, action: dict, draft: str, subject: str, body: str) -> dict:
    """What the model sees. The eval builds its cases with this too."""
    return {
        "invoice": {key: invoice.get(key) for key in INVOICE_FIELDS},
        "waiting_action": {"tool": action.get("name"), "arguments": action.get("args") or {}, "draft": draft},
        "client_reply": {"subject": subject or "", "body": body[:2000]},
    }


def classify(payload: dict, model_name: str | None = None) -> str:
    """One model call. Raises when the provider fails, so the eval can tell that from UNSURE."""
    from langchain_core.messages import HumanMessage, SystemMessage

    model_name = model_name or os.getenv("REPLY_REVIEW_MODEL") or DEFAULT_MODEL
    reasoning = {"reasoning_effort": "low"} if "gpt-oss" in model_name else {}
    messages = [
        SystemMessage(content=PROMPT_FILE.read_text()),
        HumanMessage(content=json.dumps(payload, ensure_ascii=False, default=str)),
    ]
    result = ask_model(
        model_name, lambda model: model.invoke(messages),
        temperature=0, timeout=MODEL_TIMEOUT_SECONDS, max_retries=0, max_tokens=1000, **reasoning,
    )
    return parse_verdict(result.text)


def review_reply(payload: dict) -> str:
    try:
        return classify(payload)
    except Exception as exc:
        logger.warning("Client reply could not be compared with the waiting action: %s", type(exc).__name__)
        return UNSURE
