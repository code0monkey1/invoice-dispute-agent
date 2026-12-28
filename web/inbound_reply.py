"""Run the agent for a verified, untrusted client reply.

    reply ──▶ saved ──▶ anything waiting for approval?
                          no ──▶ the agent reads the reply and proposes the next step
                          yes ─▶ does the reply make it outdated? (one small model call)
                                   yes ─▶ withdraw it, note why, then the agent as above
                                   no, unclear or failed ─▶ it stays; the card shows the reply

The reply can only cause a withdrawal. It can't approve, edit or send anything.
"""

import logging

from langchain_core.messages import HumanMessage
from langsmith import traceable

from src.domain.reply_review import WITHDRAWN_EVENT, is_outdated, withdrawn_note
from src.observability.tracer import langsmith_config, note_run_outcome
from src.services.reply_review import review_payload
from web.client_replies import MAX_REPLY_CHARS, reply_text, unread_messages
from web.presentation import EMAIL_DRAFT_TOOLS, EMAIL_LOG_LABELS, generate_draft_preview

logger = logging.getLogger("invoicechaser")


def reply_trace_inputs(inputs: dict) -> dict:
    return {
        "invoice_id": (inputs.get("invoice") or {}).get("id"),
        "subject": inputs.get("subject"),
        "body": inputs.get("body"),
    }


class InboundReplyAgent:
    def __init__(self, deps, runs, contexts):
        self._deps = deps
        self._runs = runs
        self._contexts = contexts

    @traceable(name="client_reply", process_inputs=reply_trace_inputs)
    def handle(self, invoice: dict, from_addr: str, subject: str, body: str) -> None:
        saved = self._deps.db.add_communication(
            invoice_id=invoice["id"],
            comm_type="client_reply",
            subject=subject,
            content=body[:MAX_REPLY_CHARS],
            direction="inbound",
            user_id=invoice.get("user_id"),
        )
        if invoice.get("status") == "paid":
            return

        try:
            config = self._deps.agent_session.thread_config(invoice["id"])
            owner = self._deps.db.get_user(invoice["user_id"]) if invoice.get("user_id") else None
            context = self._contexts.for_invoice(invoice["id"], owner)
            context.untrusted_input = True
            with self._runs.traced(
                "inbound_reply",
                invoice["id"],
                context,
                level=invoice.get("escalation_level"),
            ) as run:
                snapshot = self._deps.agent_session.get_state(invoice["id"])
                history = (getattr(snapshot, "values", None) or {}).get("messages", [])
                messages = [
                    *unread_messages(self._deps.db, invoice["id"], history, skip_id=(saved or {}).get("id")),
                    HumanMessage(content=reply_text(subject, body, from_addr)
                                 + "\n\nPlease analyze this reply and suggest the appropriate next action."),
                ]
                payload: dict | None = {"messages": messages}
                pending = self._deps.agent_session.pending_from_snapshot(snapshot)
                if pending is not None:
                    if self._withdraw_if_outdated(invoice, context, pending, subject, body, messages, run):
                        payload = None  # the messages are already queued
                    elif self._deps.agent_session.pending(invoice["id"]) is not None:
                        run.status = "interrupted"  # still waiting for the owner
                        return
                response = self._deps.run_agent(
                    payload,
                    context=context,
                    config=langsmith_config(config, run, untrusted_input=True),
                )
                note_run_outcome(run, response)
        except Exception as exc:
            logger.error("Agent failed to process reply for invoice %s: %s", invoice["id"], exc)

    def _withdraw_if_outdated(self, invoice, context, pending, subject, body, messages, run) -> bool:
        tool = pending.action["name"]
        is_email = tool in EMAIL_DRAFT_TOOLS
        draft = generate_draft_preview(tool, pending.state, context, pending.action.get("args", {})) if is_email else ""
        verdict = self._deps.review_reply(review_payload(invoice, pending.action, draft, subject, body))
        withdrawn = is_outdated(verdict) and self._deps.agent_session.withdraw_pending(
            invoice["id"], pending,
            "Not run: withdrawn because the client replied before the owner decided.", messages)
        run.add("reply_review", tool, {"verdict": verdict, "withdrawn": withdrawn})
        if withdrawn:
            try:
                self._deps.db.add_communication(
                    invoice_id=invoice["id"],
                    comm_type=WITHDRAWN_EVENT,
                    subject=withdrawn_note(verdict, EMAIL_LOG_LABELS.get(tool, tool), is_email=is_email),
                    content=None,
                    direction="internal",
                    user_id=invoice.get("user_id"),
                )
            except Exception:
                logger.exception("Could not note the withdrawn action for invoice %s", invoice["id"])
        return withdrawn
