"""A promised date from the client's email to the saved invoice, through the real routes and agent graph."""
import json
from datetime import date

import pytest
from langchain_core.messages import AIMessage

from src.domain import dates
from tests.fakes import tool_call
from tests.test_approve_sends_email import create_invoice, sent, signed_in  # noqa: F401
from tests.test_real_graph_payments import chat, decide, scripted  # noqa: F401
from tests.test_reply_tracking import INBOUND_DOMAIN, resend_env, sign  # noqa: F401


@pytest.fixture
def today(monkeypatch):
    clock = {"day": date(2026, 12, 26)}
    monkeypatch.setattr(dates, "utc_today", lambda: clock["day"])
    return lambda day: clock.update(day=date.fromisoformat(day))


async def reply(client, monkeypatch, invoice, text, *, header=None, arrived="2026-12-24T18:00:00.000Z"):
    import api.index as api_index
    monkeypatch.setattr(api_index.deps, "fetch_inbound_email", lambda _id: {
        "text": text, "created_at": arrived, "headers": {"date": header} if header else {}})
    token = api_index.ensure_reply_token(invoice["id"])
    body = json.dumps({"type": "email.received", "data": {
        "email_id": "em_1", "from": "Sam <ap@acme.example>", "to": [f"inv-{token}@{INBOUND_DOMAIN}"],
        "cc": [], "subject": "Re: invoice"}}).encode()
    r = await client.post("/api/email/inbound", content=body, headers=sign(body))
    assert r.status_code == 200 and r.json()["status"] == "stored", r.text


async def card(client, headers, invoice):
    r = await client.get(f"/api/invoices/{invoice['id']}/history", headers=headers)
    return r.json()["interrupt"]


@pytest.mark.parametrize("guess", ["2026-12-25", "2027-01-01", "2026-11-27", "2025-12-26"])
@pytest.mark.asyncio
async def test_friday_is_the_one_after_the_email_whatever_the_model_guesses(client, fake_db, scripted, today, monkeypatch, guess):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    scripted.replies = [tool_call("mark_invoice_pending", follow_up_date=guess)]

    await reply(client, monkeypatch, invoice, "Sorry! I'll pay by Friday.")

    assert (await card(client, headers, invoice))["args"] == {"follow_up_date": "2026-12-25"}
    today("2027-01-06")  # approving late does not move the date
    await decide(client, headers, invoice, "approve")
    assert fake_db.invoices[invoice["id"]]["follow_up_date"] == "2026-12-25"


@pytest.mark.asyncio
async def test_the_clients_time_zone_is_used(client, fake_db, scripted, today, monkeypatch):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    scripted.replies = [tool_call("mark_invoice_pending", follow_up_date="2026-12-26")]
    await reply(client, monkeypatch, invoice, "I'll pay tomorrow", arrived="2026-12-25T07:30:00Z",
                header="Thu, 24 Dec 2026 23:30:00 -0800")
    import api.index as api_index
    prompt = api_index.deps.agent_session.get_state(invoice["id"]).values["messages"][0].content
    assert "wrote this on Thursday, December 24, 2026" in prompt
    assert "Friday, December 25, 2026 (2026-12-25)" in prompt


@pytest.mark.asyncio
async def test_a_client_who_is_already_in_tomorrow_never_writes_from_the_future(client, fake_db, scripted, today, monkeypatch):
    """At 20:00 on December 26 in UTC it is already December 27 in Auckland."""
    from tests.fakes import ScriptedModel
    seen = []
    generate = ScriptedModel._generate
    monkeypatch.setattr(ScriptedModel, "_generate", lambda self, messages, *args, **kwargs: (
        seen.append(" ".join(str(m.content) for m in messages)), generate(self, messages, *args, **kwargs))[1])
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    scripted.replies = [AIMessage(content="Noted.")]
    await reply(client, monkeypatch, invoice, "I'll pay by Friday", arrived="2026-12-26T20:00:00Z",
                header="Sun, 27 Dec 2026 09:00:00 +1300")
    assert "Today is Sunday, December 27, 2026" in seen[0]
    assert "wrote this on Sunday, December 27, 2026" in seen[0]


@pytest.mark.asyncio
async def test_a_date_nobody_named_and_already_past_asks_the_owner(client, fake_db, scripted, today, monkeypatch):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    scripted.replies = [tool_call("mark_invoice_pending", follow_up_date="2025-01-03")]
    await reply(client, monkeypatch, invoice, "I'll pay as soon as I can.")

    assert await card(client, headers, invoice) is None
    history = (await client.get(f"/api/invoices/{invoice['id']}/history", headers=headers)).json()
    assert "Which date" in history["messages"][-1]["content"]


@pytest.mark.asyncio
async def test_the_owners_friday_counts_from_today(client, fake_db, scripted, today):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    scripted.replies = [tool_call("mark_invoice_pending", follow_up_date="2026-01-02")]
    body = await chat(client, headers, invoice, "The client called, they will pay by Friday")
    assert body["interrupt"]["args"]["follow_up_date"] == "2027-01-01"


@pytest.mark.asyncio
async def test_a_date_corrected_in_a_rejection_is_not_changed_back(client, fake_db, scripted, today):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    scripted.replies = [tool_call("mark_invoice_pending", follow_up_date="2027-01-01"),
                        tool_call("mark_invoice_pending", follow_up_date="2027-01-08")]
    await chat(client, headers, invoice, "The client will pay the invoice by Friday")
    body = await decide(client, headers, invoice, "reject", message="They meant Friday the 8th")
    assert body["interrupt"]["args"]["follow_up_date"] == "2027-01-08"


# --- editing the date on the card -------------------------------------------------

@pytest.mark.asyncio
async def test_the_owner_can_change_the_date_on_the_card(client, fake_db, scripted, today):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    scripted.replies = [tool_call("mark_invoice_pending", follow_up_date="2027-01-01")]
    await chat(client, headers, invoice, "The client will pay the invoice by Friday")

    body = await decide(client, headers, invoice, "approve", follow_up_date="2027-01-04")

    saved = fake_db.invoices[invoice["id"]]
    assert (saved["status"], saved["follow_up_date"]) == ("pending", "2027-01-04")
    assert body["state"]["follow_up_date"] == "2027-01-04"
    decision = next(s for s in fake_db.trace_steps if s["type"] == "human_decision")
    assert decision["payload"]["follow_up_date"] == {"proposed": "2027-01-01", "approved": "2027-01-04"}


@pytest.mark.asyncio
async def test_an_unreadable_edited_date_keeps_the_card(client, fake_db, scripted, today):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    scripted.replies = [tool_call("mark_invoice_pending", follow_up_date="2027-01-01")]
    await chat(client, headers, invoice, "The client will pay the invoice by Friday")
    r = await client.post(f"/api/invoices/{invoice['id']}/resume", headers=headers,
                          json={"decision": "approve", "follow_up_date": "2027-02-30"})
    assert r.status_code == 422
    assert (await card(client, headers, invoice))["tool"] == "mark_invoice_pending"
    assert fake_db.invoices[invoice["id"]]["status"] == "active"


# --- the optional confirmation email ------------------------------------------------

CONFIRM = "Please draft an email confirming the payment date with the client."


@pytest.mark.asyncio
async def test_the_confirmation_email_uses_the_approved_date_and_waits_for_approval(client, fake_db, scripted, today, sent):  # noqa: F811
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    scripted.replies = [tool_call("mark_invoice_pending", follow_up_date="2027-01-01"), AIMessage(content="Saved."),
                        tool_call("draft_payment_date_confirmation")]
    await chat(client, headers, invoice, "The client will pay the invoice by Friday")
    await decide(client, headers, invoice, "approve", follow_up_date="2027-01-04")
    assert sent == []  # confirming the date alone emails nobody

    body = await chat(client, headers, invoice, CONFIRM)

    assert body["interrupt"]["tool"] == "draft_payment_date_confirmation"
    assert "by Monday, January 4, 2027" in body["interrupt"]["description"]
    assert sent == []
    await decide(client, headers, invoice, "approve")
    assert len(sent) == 1 and "Monday, January 4, 2027" in sent[0]["body"]
    assert fake_db.invoices[invoice["id"]]["follow_up_date"] == "2027-01-04"


@pytest.mark.asyncio
async def test_there_is_nothing_to_confirm_without_a_saved_date(client, fake_db, scripted, today):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    body = await chat(client, headers, invoice, CONFIRM)
    assert body["interrupt"] is None
    assert "payment date" in body["messages"][-1]["content"]


@pytest.mark.asyncio
async def test_the_agent_cannot_offer_the_confirmation_by_itself(client, fake_db, scripted, today, monkeypatch):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    scripted.replies = [tool_call("draft_payment_date_confirmation"), AIMessage(content="They promised Friday.")]
    await reply(client, monkeypatch, invoice, "I'll pay by Friday")
    assert await card(client, headers, invoice) is None


# --- days overdue -------------------------------------------------------------------

@pytest.mark.asyncio
async def test_days_overdue_grow_and_a_waiting_draft_still_sends(client, fake_db, scripted, today, sent):  # noqa: F811
    headers = signed_in(fake_db)
    r = await client.post("/api/invoices", headers=headers, json={
        "invoice_id": "INV-DUE", "client_name": "Acme Corp", "client_email": "ap@acme.example",
        "invoice_amount": 1200, "due_date": "2026-12-21", "jurisdiction": "California"})
    assert r.status_code == 200, r.text
    invoice = r.json()["invoice"]
    assert (invoice["due_date"], invoice["days_overdue"]) == ("2026-12-21", 5)
    scripted.replies = [tool_call("draft_polite_reminder")]
    body = await chat(client, headers, invoice, "Draft a polite reminder")
    assert "due 5 days ago" in body["interrupt"]["description"]

    today("2027-01-20")

    assert "due 30 days ago" in (await card(client, headers, invoice))["description"]
    [listed] = (await client.get("/api/invoices", headers=headers)).json()
    assert listed["days_overdue"] == 30
    body = await decide(client, headers, invoice, "approve")
    assert body["email_status"] == "sent" and "due 30 days ago" in sent[0]["body"]
    assert body["state"]["days_overdue"] == 30


@pytest.mark.asyncio
async def test_an_invoice_needs_a_due_date_or_days_overdue(client, fake_db):
    r = await client.post("/api/invoices", headers=signed_in(fake_db), json={
        "invoice_id": "X", "client_name": "A", "client_email": "a@b.example", "invoice_amount": 1, "jurisdiction": ""})
    assert r.status_code == 422
