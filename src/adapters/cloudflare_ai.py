"""Cloudflare Workers AI through its OpenAI-compatible API (the backup AI service)."""
from typing import Any

from langchain_openai import ChatOpenAI

BASE_URL = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1"

# Unless told otherwise, Workers AI stops after 256 tokens, reasoning included. That cuts replies
# short, or leaves them empty. Groq has no such default.
MAX_TOKENS = 4096


class _WorkersAI(ChatOpenAI):
    def _get_request_payload(self, *args: Any, **kwargs: Any) -> dict:
        payload = super()._get_request_payload(*args, **kwargs)
        # `max_tokens` is the name Workers AI documents; langchain-openai sends the newer one.
        payload["max_tokens"] = payload.pop("max_completion_tokens", None) or payload.get("max_tokens") or MAX_TOKENS
        # Empty text, not null, beside a tool call: both are valid, but not every server takes null.
        for message in payload.get("messages", []):
            if message.get("content") is None:
                message["content"] = ""
        return payload


def cloudflare_model(name: str, account: str, token: str, **options: Any) -> ChatOpenAI:
    options.setdefault("max_retries", 0)
    return _WorkersAI(model=name, base_url=BASE_URL.format(account=account), api_key=token,
                      use_responses_api=False, **options)
