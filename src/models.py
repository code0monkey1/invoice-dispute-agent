"""Which AI service answers a model call: Groq, or the backup when Groq can't.

The backup is Cloudflare Workers AI, which serves the same open models. It is
used only when both of its variables are set, and only when Groq is out of
quota, down, too slow or refuses the account. A wrong or malformed answer is
not a reason to switch: that must surface, on either service.
"""
import logging
import os
from typing import Any, Callable, TypeVar

import groq
from langchain.agents.middleware import AgentMiddleware

logger = logging.getLogger("invoicechaser")
T = TypeVar("T")

# Groq's name for a model -> Cloudflare's name for the same one. A model missing here has no backup.
BACKUP_MODELS = {
    "openai/gpt-oss-120b": "@cf/openai/gpt-oss-120b",
    "openai/gpt-oss-20b": "@cf/openai/gpt-oss-20b",
}
BACKUP_PREFIX = "@cf/"

# Key rejected, account refused, model gone, too slow, over the per-minute token limit, out of quota.
UNAVAILABLE_STATUSES = {401, 403, 404, 408, 413, 429}
UNAVAILABLE_CODES = ("organization_restricted", "model_decommissioned")  # Groq sends these as 400


def _backup_credentials() -> tuple[str, str] | None:
    # Stripped: a pasted secret often ends in a line break, which is not allowed in a request header.
    account, token = (os.getenv(key, "").strip() for key in ("CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_AI_TOKEN"))
    return (account, token) if account and token else None


def groq_model(name: str, **options: Any):
    from langchain.chat_models import init_chat_model

    if name in BACKUP_MODELS and _backup_credentials():
        options.setdefault("max_retries", 0)  # go to the backup instead of waiting on Groq
    return init_chat_model(name, model_provider="groq", **options)


def backup_model(name: str, **options: Any):
    """The same model on the backup service, or None when there isn't one."""
    credentials = _backup_credentials()
    if name not in BACKUP_MODELS or credentials is None:
        return None
    # Imported here: a server that has no backup never loads it.
    from src.adapters.cloudflare_ai import cloudflare_model

    return cloudflare_model(BACKUP_MODELS[name], *credentials, **options)


def is_unavailable(exc: Exception) -> bool:
    if isinstance(exc, groq.APIConnectionError):  # includes timeouts
        return True
    if not isinstance(exc, groq.APIStatusError):
        return False
    return (exc.status_code in UNAVAILABLE_STATUSES or exc.status_code >= 500
            or any(code in str(exc) for code in UNAVAILABLE_CODES))


def _log_switch(exc: Exception) -> None:
    logger.warning("Groq is unavailable (%s); using the backup AI service", type(exc).__name__)


def ask_model(name: str, ask: Callable[[Any], T], **options: Any) -> T:
    """`ask(model)` with Groq, then once more with the backup if Groq is unavailable."""
    try:
        return ask(groq_model(name, **options))
    except Exception as exc:
        backup = backup_model(name, **options) if is_unavailable(exc) else None
        if backup is None:
            raise
        _log_switch(exc)
    return ask(backup)


class BackupModelMiddleware(AgentMiddleware):
    """The same switch for the agent. Tools, prompt and approvals are unchanged.

    Sits just outside the tracing middleware, so a trace shows both attempts and
    which service answered.
    """

    def __init__(self, backup: Any):
        super().__init__()
        self._backup = backup

    def wrap_model_call(self, request, handler):
        try:
            return handler(request)
        except Exception as exc:
            if not is_unavailable(exc):
                raise
            _log_switch(exc)
        return handler(request.override(model=self._backup))
