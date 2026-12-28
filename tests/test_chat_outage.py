"""When saved conversations can't be read, the rest of the invoice still works,
nothing is sent, and the waiting approval is there again afterwards."""
from datetime import datetime, timedelta, timezone

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import MemorySaver

from src.domain.communication import sent_since
from src.ports import ConversationStoreUnavailable
from tests.fakes import ScriptedModel, tool_call
from tests.test_approve_sends_email import create_invoice, sent, signed_in  # noqa: F401
from tests.test_real_graph_payments import chat, decide
from web.app import CHAT_UNAVAILABLE_DETAIL, CHAT_UNAVAILABLE_NOTICE


class FlakySaver(MemorySaver):
    """A conversation store that can go down and come back with its data."""
    down = False

    def _guard(name):
        def call(self, *args, **kwargs):
            if self.down:
                raise ConversationStoreUnavailable("OperationalError: connection refused")
            return getattr(MemorySaver, name)(self, *args, **kwargs)
        return call

    get_tuple, put, put_writes = _guard("get_tuple"), _guard("put"), _guard("put_writes")


@pytest.fixture
def store(monkeypatch):
    import api.index as api_index
    from src.agent import build_agent
    saver = FlakySaver()
    saver.model = ScriptedModel()
    monkeypatch.setattr(api_index.deps, "agent", build_agent(saver.model, saver))
    return saver


async def waiting_draft(client, fake_db, store):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    store.model.replies = [tool_call("draft_polite_reminder"), AIMessage(content="Done."), AIMessage(content="Done.")]
    body = await chat(client, headers, invoice, "Draft a polite reminder for this invoice")
    assert body["interrupt"]["tool"] == "draft_polite_reminder"
    return headers, invoice


async def overview(client, headers, invoice):
    r = await client.get(f"/api/invoices/{invoice['id']}/summary", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


async def post(client, headers, path, body=None):
    return await client.post(path, headers=headers, json=body)


@pytest.mark.asyncio
async def test_nothing_is_sent_during_an_outage_and_the_approval_comes_back(client, fake_db, store, sent):
    headers, invoice = await waiting_draft(client, fake_db, store)
    store.down = True

    for path, body in [
        (f"/api/invoices/{invoice['id']}/resume", {"decision": "approve"}),
        ("/api/chat", {"thread_id": f"invoice-{invoice['id']}", "message": "Any update on this invoice?"}),
        (f"/api/invoices/{invoice['id']}/escalate", None),
    ]:
        r = await post(client, headers, path, body)
        assert (r.status_code, r.json()["detail"]) == (503, CHAT_UNAVAILABLE_DETAIL), path
        assert r.headers["Retry-After"]
    r = await client.get(f"/api/invoices/{invoice['id']}/history", headers=headers)
    assert r.status_code == 503, "an empty history would look like a lost chat"
    assert sent == []
    assert fake_db.invoices[invoice["id"]]["escalation_level"] == 1

    store.down = False
    assert (await overview(client, headers, invoice))["interrupt"]["tool"] == "draft_polite_reminder"
    await decide(client, headers, invoice, "approve")
    assert len(sent) == 1


@pytest.mark.asyncio
async def test_the_invoice_page_and_list_still_load(client, fake_db, store):
    headers, invoice = await waiting_draft(client, fake_db, store)
    assert (await overview(client, headers, invoice))["chat_notice"] is None
    store.down = True

    page = await overview(client, headers, invoice)
    assert page["state"]["client_name"] == "Acme Corp"
    assert page["chat_notice"] == CHAT_UNAVAILABLE_NOTICE
    assert page["interrupt"] is None
    assert page["has_history"], "never offer to start a conversation that may exist"

    rows = (await client.get("/api/invoices", headers=headers)).json()
    assert [row["awaiting_approval"] for row in rows] == [None], "unknown, not 'nothing waiting'"


@pytest.mark.asyncio
async def test_details_and_settling_still_save(client, fake_db, store):
    headers, invoice = await waiting_draft(client, fake_db, store)
    store.down = True

    r = await client.patch(f"/api/invoices/{invoice['id']}/details", headers=headers, json={"client_name": "New Name"})
    assert r.status_code == 200, r.text
    assert r.json()["state"]["client_name"] == fake_db.invoices[invoice["id"]]["client_name"] == "New Name"

    r = await post(client, headers, f"/api/invoices/{invoice['id']}/settle")
    assert r.status_code == 200, r.text
    assert fake_db.invoices[invoice["id"]]["status"] == "paid"


@pytest.mark.asyncio
@pytest.mark.parametrize("edited", [None, "Subject: Edited\n\nHi, a reminder.\n\nThanks"])
async def test_an_outage_right_after_sending_never_sends_twice(client, fake_db, store, sent, monkeypatch, edited):
    import api.index as api_index
    headers, invoice = await waiting_draft(client, fake_db, store)
    send = api_index.deps.send_email

    def send_then_lose_the_store(*args, **kwargs):
        result = send(*args, **kwargs)
        store.down = True
        return result
    monkeypatch.setattr(api_index.deps, "send_email", send_then_lose_the_store)

    body = await decide(client, headers, invoice, "approve", message=edited)
    assert body["email_sent"] is True, "the owner is told it went out"
    assert len(sent) == 1

    # Send times are saved to the second; here the test approves within the same one.
    fake_db.communications[-1]["timestamp"] = (datetime.now(timezone.utc) + timedelta(seconds=5)).isoformat()

    # The chat never recorded the decision, so the card is back. Approving it again must not resend.
    store.down = False
    assert (await overview(client, headers, invoice))["interrupt"]["tool"] == "draft_polite_reminder"
    body = await decide(client, headers, invoice, "approve")
    assert body["email_status"] == "already_sent"
    assert len(sent) == 1
    assert (await overview(client, headers, invoice))["interrupt"] is None


def test_sent_since_compares_the_send_with_when_the_draft_was_made():
    noon = "2026-12-26T12:00:00+00:00"
    assert sent_since({"timestamp": "2026-12-26T12:00:05Z"}, noon)
    assert sent_since({"timestamp": "2026-12-26T12:00:05"}, noon)
    assert not sent_since({"timestamp": "2026-12-26T11:59:00Z"}, noon), "an earlier email of the same kind"
    assert not sent_since(None, noon)
    assert not sent_since({"timestamp": datetime.now(timezone.utc).isoformat()}, None)
