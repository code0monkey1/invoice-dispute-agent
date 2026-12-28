"""Fills "[Client Name]"-style placeholders the model leaves in a chat answer.

Prompts forbid them, but a suggested reply to a client can still contain one.
Email drafts are filled from the same stored details when they are rendered.
"""
from langchain.agents.middleware import after_model
from langchain_core.messages import AIMessage

from src.domain.email_templates import fill_draft_from_context


@after_model
def fill_answer_placeholders(state, runtime) -> dict | None:
    messages = state.get("messages") or []
    if not messages or not isinstance(messages[-1], AIMessage) or not isinstance(messages[-1].content, str):
        return None
    last = messages[-1]
    if "[" not in last.content:
        return None
    filled = fill_draft_from_context(last.content, state, runtime.context)
    if filled == last.content.strip():
        return None
    # Same id, so this replaces the model's message instead of adding one.
    return {"messages": [last.model_copy(update={"content": filled})]}
