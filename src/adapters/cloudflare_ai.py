"""Cloudflare Workers AI through its OpenAI-compatible API (the backup AI service)."""
from typing import Any

from langchain_openai import ChatOpenAI

BASE_URL = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1"


class _WorkersAI(ChatOpenAI):
    def _get_request_payload(self, *args: Any, **kwargs: Any) -> dict:
        """Send empty text, not null, beside a tool call: both are valid, but not every server takes null."""
        payload = super()._get_request_payload(*args, **kwargs)
        for message in payload.get("messages", []):
            if message.get("content") is None:
                message["content"] = ""
        return payload


def cloudflare_model(name: str, account: str, token: str, **options: Any) -> ChatOpenAI:
    options.setdefault("max_retries", 0)
    return _WorkersAI(model=name, base_url=BASE_URL.format(account=account), api_key=token,
                      use_responses_api=False, **options)
