"""The daily check for missed payment promises, through the real agent graph.

It must put exactly one email per missed date up for approval, send nothing,
and never disturb a chat that already has something waiting.
"""
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver

from src.domain.email_templates import missed_promise_draft, with_current_days_past_promise
from src.domain.promises import FOLLOW_UP_TOOL, needs_follow_up
from tests.fakes import Overrides, tool_call
from tests.test_approve_sends_email import create_invoice, sent, signed_in  # noqa: F401
from tests.test_real_graph_payments import chat, decide, scripted  # noqa: F401

PROMISED = date(2026, 11, 13)
SENDER = SimpleNamespace(freelancer_name="Dana Lee", freelancer_email="dana@studio.example",
                         business_name="Lee Studio", default_payment_terms="Net 30")


def run_check(today):
    from web.bootstrap import runtime
    return runtime.missed_promises.prepare_follow_ups(today)


def waiting(invoice):
    import api.index as api_index
    return api_index.deps.agent_session.pending(invoice["id"])


def chat_messages(invoice):
    import api.index as api_index
    return api_index.deps.agent_session.get_state(invoice["id"]).values.get("messages", [])


def set_today(monkeypatch, today):
    monkeypatch.setattr("src.domain.email_templates.utc_today", lambda: today)


@pytest.fixture
def no_model(monkeypatch):
    """Fails the test if the check calls the AI model."""
    import api.index as api_index
    from src.agent import build_agent
    from tests.fakes import ScriptedModel

    class Forbidden(ScriptedModel):
        def _generate(self, *args, **kwargs):
            raise AssertionError("the daily check called the model")

    monkeypatch.setattr(api_index.deps, "agent", build_agent(Forbidden(), MemorySaver()))


async def promised_invoice(client, fake_db, promised=PROMISED, **fields):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    fake_db.invoices[invoice["id"]].update({"status": "pending", "follow_up_date": promised.isoformat(), **fields})
    return headers, invoice


# ─── The rule and the wording ────────────────────────────────────────────────

@pytest.mark.parametrize("today,expected", [
    (date(2026, 11, 12), False), (PROMISED, False),
    (date(2026, 11, 14), True), (date(2026, 12, 13), True), (date(2026, 12, 14), False),
])
def test_a_promise_is_missed_from_the_day_after_and_for_a_month(today, expected):
    invoice = {"status": "pending", "follow_up_date": "2026-11-13", "invoice_amount": 100, "amount_paid": 0}
    assert needs_follow_up(invoice, today) is expected


@pytest.mark.parametrize("change", [
    {"status": "paid"}, {"status": "active"}, {"amount_paid": 100}, {"follow_up_date": None}, {"follow_up_date": "Friday"},
])
def test_invoices_without_an_open_promise_are_left_alone(change):
    invoice = {"status": "pending", "follow_up_date": "2026-11-13", "invoice_amount": 100, "amount_paid": 0, **change}
    assert not needs_follow_up(invoice, date(2026, 11, 20))


STATE = {"client_name": "Acme Corp", "invoice_id": "INV-7", "invoice_amount": 1850, "amount_paid": 350,
         "follow_up_date": "2026-12-31"}


def test_the_email_names_the_date_the_days_and_the_balance():
    assert missed_promise_draft(STATE, SENDER, date(2027, 1, 1)) == (
        "Subject: Payment Follow-up - Invoice #INV-7\n\n"
        "Hi Acme Corp,\n\n"
        "You let me know that Invoice #INV-7 would be paid by Thursday, December 31, 2026. "
        "That date passed 1 day ago, and I haven't received the payment yet.\n\n"
        "The remaining balance is $1,500.00. Please send the payment as soon as you can, "
        "or reply with the date I can expect it.\n\n"
        "If you've already paid, thank you, and please disregard this message.\n\n"
        "Best regards,\nDana Lee\nLee Studio\ndana@studio.example"
    )


def test_the_day_count_is_corrected_without_touching_the_owners_edits():
    draft = "Hello!\n\nThat date passed 1 day ago, I waited 9 days for a reply."
    assert with_current_days_past_promise(draft, "2026-12-31", date(2027, 1, 3)) == (
        "Hello!\n\nThat date passed 3 days ago, I waited 9 days for a reply.")
    assert with_current_days_past_promise(draft, None, date(2027, 1, 3)) == draft


# ─── The daily check ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_nothing_happens_until_the_date_is_over(client, fake_db, no_model):
    _, invoice = await promised_invoice(client, fake_db)
    assert run_check(PROMISED) == {}
    assert waiting(invoice) is None


@pytest.mark.asyncio
async def test_one_draft_waits_and_nothing_is_sent(client, fake_db, no_model, sent, monkeypatch):
    today = PROMISED + timedelta(days=1)
    set_today(monkeypatch, today)
    headers, invoice = await promised_invoice(client, fake_db)

    assert run_check(today) == {"prepared": 1}
    assert run_check(today) == {"waiting": 1}  # a repeated run adds nothing

    page = (await client.get(f"/api/invoices/{invoice['id']}/history", headers=headers)).json()
    assert page["interrupt"]["tool"] == FOLLOW_UP_TOOL
    assert "That date passed 1 day ago" in page["interrupt"]["description"]
    assert "Friday, November 13, 2026" in page["messages"][-1]["content"]
    assert len(page["messages"]) == 1
    listed = (await client.get("/api/invoices", headers=headers)).json()
    assert listed[0]["pending_action"] == FOLLOW_UP_TOOL
    assert sent == [] and fake_db.communications == []


@pytest.mark.asyncio
async def test_approving_days_later_sends_the_current_count(client, fake_db, scripted, sent, monkeypatch):
    set_today(monkeypatch, PROMISED + timedelta(days=1))
    headers, invoice = await promised_invoice(client, fake_db)
    run_check(PROMISED + timedelta(days=1))
    page = (await client.get(f"/api/invoices/{invoice['id']}/history", headers=headers)).json()

    set_today(monkeypatch, PROMISED + timedelta(days=4))
    body = await decide(client, headers, invoice, "approve", message=page["interrupt"]["description"])

    assert body["email_status"] == "sent" and body["interrupt"] is None
    assert [s["to"] for s in sent] == ["ap@acme.example"]
    assert "That date passed 4 days ago" in sent[0]["body"]
    assert [c["type"] for c in fake_db.communications] == ["Missed Promise Follow-up"]
    saved = fake_db.invoices[invoice["id"]]
    assert (saved["status"], saved["follow_up_date"]) == ("pending", PROMISED.isoformat())


@pytest.mark.parametrize("decision", ["approve", "reject"])
@pytest.mark.asyncio
async def test_a_missed_date_is_followed_up_once_and_a_new_date_again(client, fake_db, scripted, sent, monkeypatch, decision):
    today = PROMISED + timedelta(days=1)
    set_today(monkeypatch, today)
    headers, invoice = await promised_invoice(client, fake_db)
    run_check(today)
    await decide(client, headers, invoice, decision)

    assert run_check(today + timedelta(days=1)) == {"done": 1}
    assert waiting(invoice) is None

    fake_db.invoices[invoice["id"]]["follow_up_date"] = "2026-11-20"
    assert run_check(date(2026, 11, 20)) == {}
    assert run_check(date(2026, 11, 21)) == {"prepared": 1}
    assert waiting(invoice).action["args"] == {"promised_date": "2026-11-20"}


@pytest.mark.asyncio
async def test_a_waiting_approval_is_kept_and_the_follow_up_comes_after_it(client, fake_db, scripted, sent, monkeypatch):
    today = PROMISED + timedelta(days=1)
    set_today(monkeypatch, today)
    headers, invoice = await promised_invoice(client, fake_db)
    scripted.replies = [tool_call("mark_invoice_paid")]
    await chat(client, headers, invoice, "The client says they paid the invoice")

    assert run_check(today) == {"waiting": 1}
    assert waiting(invoice).action["name"] == "mark_invoice_paid"

    await decide(client, headers, invoice, "reject", message="It hasn't arrived")
    assert run_check(today + timedelta(days=1)) == {"prepared": 1}


@pytest.mark.asyncio
async def test_a_chat_that_is_still_running_is_not_disturbed(client, fake_db, no_model, monkeypatch):
    import api.index as api_index
    _, invoice = await promised_invoice(client, fake_db)
    session = api_index.deps.agent_session
    running = SimpleNamespace(values={}, tasks=(), next=("model",), created_at=datetime.now(timezone.utc).isoformat(),
                              metadata={"source": "loop"})
    monkeypatch.setattr(session, "get_state", lambda invoice_id: running)
    assert run_check(PROMISED + timedelta(days=1)) == {"busy": 1}


@pytest.mark.asyncio
async def test_a_run_cut_short_is_finished_by_the_next_one(client, fake_db, no_model, monkeypatch):
    import api.index as api_index
    _, invoice = await promised_invoice(client, fake_db)
    agent = api_index.deps.agent

    def crash(*args, **kwargs):
        raise RuntimeError("stopped")

    monkeypatch.setattr(api_index.deps, "agent", Overrides(agent, invoke=crash))
    assert run_check(PROMISED + timedelta(days=1)) == {"failed": 1}
    monkeypatch.setattr(api_index.deps, "agent", agent)

    assert run_check(PROMISED + timedelta(days=2)) == {"prepared": 1}
    assert len(chat_messages(invoice)) == 1  # the same message, not a second one


@pytest.mark.asyncio
async def test_one_broken_invoice_does_not_stop_the_others(client, fake_db, no_model):
    _, first = await promised_invoice(client, fake_db)
    fake_db.invoices["broken"] = {**fake_db.invoices[first["id"]], "id": "broken", "invoice_amount": 50}
    from web.bootstrap import runtime
    context_for = runtime.missed_promises._context_for

    def fail_for_broken(invoice):
        if invoice["id"] == "broken":
            raise RuntimeError("no sender")
        return context_for(invoice)

    runtime.missed_promises._context_for = fail_for_broken
    try:
        assert run_check(PROMISED + timedelta(days=1)) == {"prepared": 1, "failed": 1}
    finally:
        runtime.missed_promises._context_for = context_for
    assert waiting(first) is not None


def test_the_model_is_never_offered_the_follow_up_tool():
    from src.middleware.dynamic_tools import tools_for_level
    assert all(FOLLOW_UP_TOOL not in {t.name for t in tools_for_level(level)} for level in range(4))


@pytest.mark.asyncio
async def test_the_model_cannot_call_it_either(client, fake_db, scripted):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    scripted.replies = [tool_call(FOLLOW_UP_TOOL, promised_date="2026-11-13"), AIMessage(content="Okay.")]
    body = await chat(client, headers, invoice, "What should I do about this invoice?")
    assert body["interrupt"] is None


def test_the_store_asks_for_pending_invoices_in_the_window(monkeypatch):
    from src.adapters import supabase
    seen = []
    monkeypatch.setattr(supabase, "_supabase_rest_request", lambda *args, query, **kw: seen.append(query))
    assert supabase.get_promises_between("2026-10-15", "2026-11-14") == []
    assert {("status", "eq.pending"), ("follow_up_date", "gte.2026-10-15"),
            ("follow_up_date", "lt.2026-11-14")} <= set(seen[0])


# ─── The schedule ────────────────────────────────────────────────────────────

def test_the_schedule_runs_daily_once_the_day_is_over_everywhere():
    from vercel.schedules import get_registered_schedules

    import jobs.missed_promises  # noqa: F401
    config = json.loads(Path("vercel.json").read_text())["schedules"]
    assert config == {"missed-promises": {"root": ".", "entrypoint": "jobs.missed_promises", "runtime": "python"}}
    (entry,) = get_registered_schedules()
    assert str(entry.cron) == "0 12 * * *"


def test_a_failed_follow_up_marks_the_run_as_failed(monkeypatch):
    from jobs.missed_promises import prepare_follow_ups
    from web.bootstrap import runtime
    monkeypatch.setattr(runtime.missed_promises, "prepare_follow_ups", lambda today: {"prepared": 1, "failed": 2})
    with pytest.raises(RuntimeError, match="2 follow-up"):
        prepare_follow_ups()
