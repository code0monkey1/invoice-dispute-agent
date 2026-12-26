from langchain.agents import AgentState
from dataclasses import dataclass
from datetime import date


class InvoiceDisputeState(AgentState):
    client_name: str
    client_email: str
    invoice_amount: float
    amount_paid: float
    balance_due: float
    invoice_id: str
    days_overdue: int
    escalation_level: int        # 1=friendly, 2=formal, 3=legal
    communication_history: list  # [{"type": str, "content": str, "timestamp": str}]
    jurisdiction: str            # e.g., "California", "England and Wales"
    status: str                  # active, pending, paid
    follow_up_date: str          # YYYY-MM-DD the client promised to pay by (status pending)
    due_date: str                # YYYY-MM-DD, '' for invoices saved before due dates were stored
    gmail_thread_id: str         # Gmail thread ID for tracking replies
    gmail_message_ids: list      # List of sent message IDs


@dataclass
class FreelancerContext:
    """Per-request context describing who the email is being sent on behalf of.

    Populated from the authenticated user's profile or per-invoice sender overrides.
    Defaults are intentionally placeholder values for unauthenticated/uninitialized
    contexts — never used in production multi-tenant flows.
    """
    freelancer_name: str = "Your Name"
    freelancer_email: str = "your-email@example.com"
    business_name: str = "Your Business"
    default_payment_terms: str = "Net 30"
    user_id: str = ""
    invoice_context_summary: str = ""
    # Set by the API for the length of one traced agent run (src/observability).
    trace_run_id: str | None = None
    # True for runs started by text from outside the app (a client's reply).
    # Such runs can't use tools that change state without an approval step.
    untrusted_input: bool = False
    # The day the message that started this run was written, and its text. Dates
    # in it are counted from that day. Not set when a run resumes after a decision.
    message_date: date | None = None
    message_text: str = ""
    # Set only by the authorized current owner chat request, never persisted.
    required_draft_tool: str | None = None
    # Informational owner turns and completed email approvals cannot redraft.
    suppress_email_drafts: bool = False
