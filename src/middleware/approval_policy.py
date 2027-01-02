"""The one list of which tools need the owner's approval."""

# Which tools wait for the user's approval before they run. The eval's HITL
# check (evals/checks.py) reads this too, so the rule and its test can't drift.
APPROVAL_REQUIRED = {
    "draft_polite_reminder": True,
    "draft_invoice_delivery_email": True,
    "draft_formal_demand_letter": True,
    "draft_final_notice": True,
    "draft_missed_promise_followup": True,
    "draft_payment_date_confirmation": True,
    "update_invoice_details": False,
    "check_invoice_status": False,
    "escalate_dispute": True,
    "lookup_small_claims_procedures": False,
    "generate_court_filing_guide": False,
    "mark_invoice_pending": True,
    "mark_invoice_paid": True,
    "record_partial_payment": True,
}
