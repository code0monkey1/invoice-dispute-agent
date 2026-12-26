"""Test-only localhost app with the real routes and an isolated Supabase stand-in."""

import os
from unittest.mock import patch

import uvicorn
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import MemorySaver

from tests.fakes import FakeDB, ScriptedModel, tool_call

# A signed-in freelancer; tests sign their own token for this id with SECRET_KEY.
OWNER = {"id": "browser-owner", "email": "dana@example.test", "name": "Dana Lee"}


class ReminderModel(ScriptedModel):
    """Proposes to escalate when asked, drafts a reminder for any other owner message. Never calls a real model."""

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        asked = isinstance(messages[-1], HumanMessage)
        tool = "escalate_dispute" if "escalate" in str(messages[-1].content).lower() else "draft_polite_reminder"
        reply = tool_call(tool) if asked else AIMessage(content="Done.")
        return ChatResult(generations=[ChatGeneration(message=reply)])


def main() -> None:
    os.environ.update(
        PYTHON_DOTENV_DISABLED="1",
        LANGSMITH_TRACING="false",
        DATABASE_URL="",
        GROQ_API_KEY="browser-test",
        TAVILY_API_KEY="browser-test",
        SUPABASE_URL="http://127.0.0.1:1",
        SUPABASE_KEY="browser-test",
        SECRET_KEY="browser-test-secret-do-not-use-in-production",
    )

    from api.index import app, deps
    from src.agent import build_agent
    from src.services import conversation_summary

    store = FakeDB()
    store.users[OWNER["id"]] = dict(OWNER)
    deps.agent = build_agent(ReminderModel(), MemorySaver())
    deps.gmail_tokens = lambda user_id: ("access", "refresh")
    deps.send_email = lambda *args, **kwargs: {"id": "browser-message", "threadId": "browser-thread"}

    def request(method, table, query=None, payload=None, prefer=None, **_):
        return store.handle(method, [table], query=query, payload=payload, prefer=prefer)

    with (patch.object(deps.db, "_supabase_rest_request", side_effect=request),
          patch.object(conversation_summary, "_call_model", return_value="A reminder was sent to the client.")):
        uvicorn.run(app, host="127.0.0.1", port=8769)


if __name__ == "__main__":
    main()
