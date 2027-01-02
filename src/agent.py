from dotenv import load_dotenv

load_dotenv()

from langchain.agents import create_agent
import os
from langchain.agents.middleware import HumanInTheLoopMiddleware

from src.checkpointer import make_checkpointer
from src.models import BackupModelMiddleware, backup_model, groq_model
from src.state import InvoiceDisputeState, FreelancerContext
from src.middleware.dynamic_tools import dynamic_tool_middleware, enforce_tool_gate
from src.middleware.approval_policy import APPROVAL_REQUIRED
from src.middleware.dynamic_prompts import escalation_prompt
from src.middleware.placeholders import fill_answer_placeholders
from src.middleware.promise_dates import settle_promise_dates
from src.middleware.run_limits import run_limit_middleware
from src.middleware.tracing import tracing_middleware

from src.tools.drafting import (
    draft_payment_date_confirmation,
    draft_invoice_delivery_email,
    draft_polite_reminder,
    draft_formal_demand_letter,
    draft_final_notice,
    draft_missed_promise_followup,
)
from src.tools.invoice import check_invoice_status
from src.tools.legal import lookup_small_claims_procedures, generate_court_filing_guide
from src.tools.escalation import escalate_dispute, update_invoice_details
from src.tools.payment_tools import mark_invoice_pending, mark_invoice_paid, record_partial_payment

ALL_TOOLS = [
    draft_payment_date_confirmation,
    update_invoice_details,
    check_invoice_status,
    draft_invoice_delivery_email,
    draft_polite_reminder,
    escalate_dispute,
    draft_formal_demand_letter,
    lookup_small_claims_procedures,
    generate_court_filing_guide,
    draft_final_notice,
    mark_invoice_pending,
    mark_invoice_paid,
    record_partial_payment,
    # Proposed only by the daily check (src/usecases/missed_promises.py): no level offers it to the model.
    draft_missed_promise_followup,
]

# Groq retires models over time, so the model is configurable. The default
# must support tool calling, which the agent depends on.
# An empty value (e.g. an unset CI variable) means "use the default".
GROQ_MODEL = os.getenv("GROQ_MODEL") or "openai/gpt-oss-120b"

# One stuck call must not use up the server's whole 60-second limit.
MODEL_TIMEOUT_SECONDS = 20

model = groq_model(GROQ_MODEL, timeout=MODEL_TIMEOUT_SECONDS)
backup = backup_model(GROQ_MODEL, timeout=MODEL_TIMEOUT_SECONDS)  # None unless it is configured

# Each invoice's conversation: Postgres when DATABASE_URL is set, memory for local runs
# (checkpointer_status() says which, and whether it works; /api/health reports it).
checkpointer, checkpointer_status = make_checkpointer(os.getenv("DATABASE_URL"))


def build_agent(model, checkpointer, backup=None):
    """The agent graph. Tests build it with a scripted model to exercise real HITL flows.

    `backup` answers when `model`'s service is unavailable (src/models.py).
    """
    return create_agent(
        model=model,
        tools=ALL_TOOLS,
        checkpointer=checkpointer,
        state_schema=InvoiceDisputeState,
        context_schema=FreelancerContext,
        middleware=[
            dynamic_tool_middleware,
            escalation_prompt,
            *([BackupModelMiddleware(backup)] if backup is not None else []),
            # Innermost model-call wrapper: records the prompt and tools as sent.
            tracing_middleware,
            HumanInTheLoopMiddleware(
                interrupt_on=APPROVAL_REQUIRED,
                description_prefix="APPROVAL REQUIRED: Review this draft before sending",
            ),
            fill_answer_placeholders,
            # Listed after HITL so it runs before it: the card shows the settled date.
            settle_promise_dates,
            # Listed after HITL so its after_model runs first: refused calls never reach approval.
            enforce_tool_gate,
            # Listed last so its after_model counts every model call, including
            # ones the gate sends straight back to the model.
            run_limit_middleware,
        ],
    )


agent = build_agent(model, checkpointer, backup)
