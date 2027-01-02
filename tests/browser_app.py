"""Test-only localhost app with the real routes and an isolated Supabase stand-in."""

import os
import re
from datetime import timedelta
from unittest.mock import patch

import uvicorn
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import MemorySaver

from src.domain.dates import utc_today
from tests.fakes import FakeDB, ScriptedModel, pdf, tool_call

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


# What a client can send, by the email id in the webhook that announces it.
RECEIPT_EMAIL, PART_PAYMENT_EMAIL = "client-sends-a-receipt", "client-paid-a-part"
INBOUND = {
    RECEIPT_EMAIL: {
        "text": "Hi Dana,\n\nThe invoice is paid. The bank's receipt is attached.\n\nMaple Studio",
        "attachments": [{"id": "receipt-file", "filename": "bank-receipt.pdf", "content_type": "application/pdf"}],
    },
    PART_PAYMENT_EMAIL: {
        "text": "We paid $400.00 by bank transfer on 2026-12-22. Transaction ID: FT-60233. The rest follows in January.",
    },
}
RECEIPT = pdf(["First Harbor Bank", "Payment completed", "We paid $1,200.00 on 2026-12-21",
               "Transaction ID: FT-58120", "For invoice INV-31"])


def read_payment(email: str, documents: list[dict]) -> dict:
    """Stands in for the model that reads the client's email and PDFs."""
    text = "\n".join([*(d["text"] for d in documents), email])
    paid = re.search(r"We paid \$([\d,.]+)[^\n]*? on (\d{4}-\d\d-\d\d)", text)
    return {"status": "completed", "amount": float(paid[1].replace(",", "")), "currency": "USD", "paid_on": paid[2],
            "reference": re.search(r"Transaction ID: ([\w-]+)", text)[1], "quote": paid[0]}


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
        RESEND_INBOUND_DOMAIN="inbound.example.test",
        RESEND_WEBHOOK_SECRET="whsec_YnJvd3Nlci10ZXN0LXdlYmhvb2stc2VjcmV0",  # "browser-test-webhook-secret"
    )

    from api.index import app, deps
    from src.agent import build_agent
    from src.domain.invoice import parse_public_invoice_id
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

    deps.fetch_inbound_email = INBOUND.__getitem__
    deps.fetch_attachment = lambda email_id, attachment_id, max_bytes: RECEIPT
    deps.read_payment_proof = read_payment

    def by_reply_token(token):
        """A test can't see the real token, so here inv31 is the token of INV-31."""
        return next((row for row in store.invoices.values()
                     if parse_public_invoice_id(row["id"]).replace("-", "").lower() == token), None)

    def request(method, table, query=None, payload=None, prefer=None, **_):
        return store.handle(method, [table], query=query, payload=payload, prefer=prefer)

    with (patch.object(deps.db, "_supabase_rest_request", side_effect=request),
          patch.object(deps.db, "get_invoice_by_reply_token", side_effect=by_reply_token),
          patch.object(deps.db, "upload_invoice_file", side_effect=lambda bucket, path, *_: path),
          patch.object(deps.db, "sign_invoice_file", return_value="https://files.example.test/bank-receipt.pdf"),
          patch.object(conversation_summary, "_call_model", return_value="A reminder was sent to the client.")):
        uvicorn.run(app, host="127.0.0.1", port=8769)


if __name__ == "__main__":
    main()
