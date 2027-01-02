"""Test-only localhost app with the real routes and an isolated Supabase stand-in."""

import os
from datetime import timedelta
from unittest.mock import patch

import uvicorn
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import MemorySaver

from src.domain.dates import utc_today
from tests.fakes import FakeDB, ScriptedModel, tool_call

# A signed-in freelancer; tests sign their own token for this id with SECRET_KEY.
OWNER = {"id": "browser-owner", "email": "dana@example.test", "name": "Dana Lee"}


class ReminderModel(ScriptedModel):
    """Picks a tool from the owner's words (a friendly reminder by default), and never calls a real model."""

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        text = str(messages[-1].content)
        if not isinstance(messages[-1], HumanMessage):
            reply = AIMessage(content="Done.")
        elif "promised" in text.lower():
            # A promise that was due yesterday, for the follow-up on a missed one.
            reply = tool_call("mark_invoice_pending", follow_up_date=(utc_today() - timedelta(days=1)).isoformat())
        elif "will pay by" in text:
            # A bad guess at the date, as a model without a calendar makes: the app must correct it.
            reply = tool_call("mark_invoice_pending", follow_up_date="2020-01-03")
        elif "confirming the payment date" in text:
            reply = tool_call("draft_payment_date_confirmation")
        elif "escalate" in text.lower():
            reply = tool_call("escalate_dispute")
        else:
            reply = tool_call("draft_polite_reminder")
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

    def run_daily_check():
        from jobs.missed_promises import prepare_follow_ups
        prepare_follow_ups()
        return {}

    # Stands in for Vercel's scheduler. First in line, before the page fallback.
    app.add_api_route("/test-only/daily-check", run_daily_check, methods=["POST"])
    app.router.routes.insert(0, app.router.routes.pop())

    def request(method, table, query=None, payload=None, prefer=None, **_):
        return store.handle(method, [table], query=query, payload=payload, prefer=prefer)

    with (patch.object(deps.db, "_supabase_rest_request", side_effect=request),
          patch.object(conversation_summary, "_call_model", return_value="A reminder was sent to the client.")):
        uvicorn.run(app, host="127.0.0.1", port=8769)


if __name__ == "__main__":
    main()
