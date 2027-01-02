"""The draft tools. Their wording lives in src/domain/email_templates.py, so the
shared wording preserves both the tool-result and approval-card contracts."""
from langchain.tools import tool, ToolRuntime

from src.domain.email_templates import invoice_delivery_draft, missed_promise_draft, render_draft


@tool
def draft_invoice_delivery_email(subject: str, body: str, runtime: ToolRuntime) -> str:
    """Prepare an invoice-delivery draft for the owner's review card. This does not send email.

    Call this tool before requesting approval; delivery requires the owner's later card approval.
    Include a concise subject and body.

    Write the real client name, invoice details and your signature from the system prompt;
    use actual values and omit missing details rather than leaving template placeholders."""
    return invoice_delivery_draft(runtime.state, runtime.context)


@tool
def draft_polite_reminder(runtime: ToolRuntime) -> str:
    """Draft a polite payment reminder email for an overdue invoice. Use at escalation level 1."""
    return render_draft("draft_polite_reminder", runtime.state, runtime.context, tool_result=True)


@tool
def draft_formal_demand_letter(runtime: ToolRuntime) -> str:
    """Draft a formal demand letter referencing the agreed payment terms. Use at escalation level 2."""
    return render_draft("draft_formal_demand_letter", runtime.state, runtime.context, tool_result=True)


@tool
def draft_final_notice(runtime: ToolRuntime) -> str:
    """Draft a final notice before legal action. Use at escalation level 3."""
    return render_draft("draft_final_notice", runtime.state, runtime.context, tool_result=True)


@tool
def draft_missed_promise_followup(promised_date: str, runtime: ToolRuntime) -> str:
    """Draft a follow-up email after the client missed the date they promised to pay by."""
    return missed_promise_draft(runtime.state, runtime.context)


@tool
def draft_payment_date_confirmation(runtime: ToolRuntime) -> str:
    """Draft a short email confirming the saved payment date with the client. Use only when the owner asks for it."""
    return render_draft("draft_payment_date_confirmation", runtime.state, runtime.context, tool_result=True)
