"""From a client's email to the owner's decision, through the real webhook and routes.

The model that reads the text is replaced; the PDFs, the rules, the storage
calls and the approval are real. Whatever the client sends, the invoice only
changes when its owner says so.
"""
import base64
import hashlib
import hmac
import json
import time
import uuid

import pytest
from langgraph.checkpoint.memory import MemorySaver

from tests.fakes import Overrides, ScriptedModel, pdf, tool_call
from tests.test_approve_sends_email import create_invoice, fake_agent, sent, signed_in  # noqa: F401

SECRET = b"test-webhook-signing-key-32bytes!"
DOMAIN = "abc123.resend.app"
RECEIPT = ["Payment receipt for invoice INV-SEND-1", "Paid $1,000.00 on 2026-12-20", "Transaction ID TXN-88213"]


def claim(**changes):
    return {"status": "completed", "amount": 1000, "currency": "USD", "paid_on": "2026-12-20", "reference": "TXN-88213",
            "invoice_number": "INV-SEND-1", "quote": "Paid $1,000.00 on 2026-12-20", **changes}


class Inbox:
    """The client's side: sends signed webhooks whose email and files come from here."""

    def __init__(self, client, api, monkeypatch):
        self.client, self.api = client, api
        self.answer, self.read, self.files, self.agent_runs = claim(), [], {}, []
        monkeypatch.setenv("RESEND_INBOUND_DOMAIN", DOMAIN)
        monkeypatch.setenv("RESEND_WEBHOOK_SECRET", "whsec_" + base64.b64encode(SECRET).decode())
        monkeypatch.setattr(api.deps, "fetch_inbound_email", lambda email_id: self.email)
        monkeypatch.setattr(api.deps, "fetch_attachment", lambda email_id, file_id, limit: self.files[file_id])
        monkeypatch.setattr(api.deps, "read_payment_proof", self._read)

    def _read(self, email, documents):
        self.read.append((email, documents))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    async def reply(self, invoice, text="Please see attached.", files=(), sender="ap@acme.example", email_id=None):
        self.files = {str(uuid.uuid4()): content for content in files}
        self.email = {"text": text, "attachments": [
            {"id": key, "filename": f"receipt-{n}.pdf", "content_type": "application/pdf", "size": 1}
            for n, key in enumerate(self.files)]}
        token = self.api.ensure_reply_token(invoice["id"])
        body = json.dumps({"type": "email.received", "data": {
            "email_id": email_id or str(uuid.uuid4()), "from": sender,
            "to": [f"inv-{token}@{DOMAIN}"], "subject": "Re: invoice"}}).encode()
        ts = str(int(time.time()))
        sig = base64.b64encode(hmac.new(SECRET, f"m.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
        r = await self.client.post("/api/email/inbound", content=body, headers={
            "svix-id": "m", "svix-timestamp": ts, "svix-signature": f"v1,{sig}"})
        assert r.status_code == 200, r.text
        return r.json()["status"]


@pytest.fixture
def api():
    import api.index as api_index
    return api_index


@pytest.fixture
def inbox(client, api, monkeypatch, fake_agent):  # noqa: F811
    monkeypatch.setattr(api.deps, "run_agent", lambda *a, **k: box.agent_runs.append(a) or {"messages": []})
    monkeypatch.setattr(api.deps, "agent_session", Overrides(
        api.deps.agent_session, add_without_running=lambda *a: None))
    box = Inbox(client, api, monkeypatch)
    return box


async def proofs(client, invoice, headers):
    r = await client.get(f"/api/invoices/{invoice['id']}/payment-proofs", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["proofs"]


@pytest.mark.asyncio
async def test_a_matching_receipt_waits_for_the_owner(client, fake_db, inbox):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    total = fake_db.invoices[invoice["id"]]["invoice_amount"]
    inbox.answer = claim(amount=total, quote=f"Paid ${total:,.2f} on 2026-12-20")
    receipt = pdf([RECEIPT[0], f"Paid ${total:,.2f} on 2026-12-20", RECEIPT[2]])

    assert await inbox.reply(invoice, files=[receipt]) == "stored"

    [proof] = await proofs(client, invoice, headers)
    assert (proof["status"], proof["verdict"], proof["reference"]) == ("waiting", "matches", "TXN-88213")
    assert "TXN-88213" in inbox.read[0][1][0]["text"]  # the model got the PDF's own text
    assert fake_db.invoices[invoice["id"]]["status"] == "active"  # nothing settles by itself
    assert inbox.agent_runs == []
    listed = (await client.get("/api/invoices", headers=headers)).json()[0]
    assert listed["payment_proof_waiting"] is True

    r = await client.post(f"/api/invoices/{invoice['id']}/payment-proofs/{proof['id']}/settle", headers=headers)
    assert r.status_code == 200 and r.json()["invoice"]["status"] == "paid"
    [proof] = await proofs(client, invoice, headers)
    assert proof["status"] == "accepted"
    log = [c for c in fake_db.communications if c["type"] == "invoice_settled"]
    assert len(log) == 1 and "TXN-88213" in log[0]["content"] and "receipt-0.pdf" in log[0]["content"]


@pytest.mark.asyncio
async def test_payment_details_without_a_pdf_are_evidence_too(client, fake_db, inbox):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    text = "We sent the payment yesterday, transaction ID TXN-88213."
    inbox.answer = claim(amount=None, invoice_number=None, paid_on=None, quote="We sent the payment yesterday")

    await inbox.reply(invoice, text)

    [proof] = await proofs(client, invoice, headers)
    assert proof["verdict"] == "unclear" and proof["files"] == [] and proof["reference"] == "TXN-88213"
    assert proof["email_text"] == text


@pytest.mark.asyncio
@pytest.mark.parametrize("text, answer", [
    ("Thanks, will look at it.", None),                                    # not worth a model call
    ("We will send the payment on Friday.", claim(status="scheduled")),
    ("We paid this already.", claim(amount=None, reference=None, quote="We paid this already")),  # no details
])
async def test_other_replies_still_go_to_the_agent(client, fake_db, inbox, text, answer):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    inbox.answer = answer
    await inbox.reply(invoice, text)
    assert await proofs(client, invoice, headers) == []
    assert len(inbox.agent_runs) == 1
    assert len(inbox.read) == (0 if answer is None else 1)


@pytest.mark.asyncio
async def test_a_returned_unpaid_invoice_is_not_evidence(client, fake_db, inbox):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    inbox.answer = claim(status="none")
    await inbox.reply(invoice, "What is this for?", files=[pdf(["Invoice INV-SEND-1", "Amount due $1,000.00"])])
    assert await proofs(client, invoice, headers) == [] and len(inbox.agent_runs) == 1
    assert fake_db.storage == {}


@pytest.mark.asyncio
async def test_a_part_payment_is_recorded_once_and_the_chase_goes_on(client, fake_db, inbox):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    total = fake_db.invoices[invoice["id"]]["invoice_amount"]
    inbox.answer = claim(amount=100, quote="Paid $100.00")
    await inbox.reply(invoice, files=[pdf([RECEIPT[0], "Paid $100.00", RECEIPT[2]])])
    [proof] = await proofs(client, invoice, headers)
    assert proof["verdict"] == "partial"

    url = f"/api/invoices/{invoice['id']}/payment-proofs/{proof['id']}/record-payment"
    r = await client.post(url, headers=headers)
    assert r.json()["invoice"]["amount_paid"] == 100 and r.json()["invoice"]["status"] == "active"
    assert (await client.post(url, headers=headers)).status_code == 409  # a second tap
    assert fake_db.invoices[invoice["id"]]["amount_paid"] == 100

    # The same receipt again is flagged, not counted.
    await inbox.reply(invoice, files=[pdf([RECEIPT[0], "Paid $100.00", RECEIPT[2]])])
    again = next(p for p in await proofs(client, invoice, headers) if p["status"] == "waiting")
    assert again["verdict"] == "mismatch"
    assert (await client.post(url.replace(proof["id"], again["id"]), headers=headers)).status_code == 409
    assert fake_db.invoices[invoice["id"]]["invoice_amount"] == total


@pytest.mark.asyncio
async def test_a_receipt_used_for_another_invoice_is_flagged(client, fake_db, inbox):
    headers = signed_in(fake_db)
    first = await create_invoice(client, headers)
    second = await create_invoice(client, headers, invoice_id="INV-SEND-2")
    await inbox.reply(first, files=[pdf(RECEIPT)])
    await inbox.reply(second, files=[pdf(RECEIPT)])
    [proof] = await proofs(client, second, headers)
    assert proof["verdict"] == "mismatch"
    assert any(c["id"] == "reused" and "INV-SEND-1" in c["text"] for c in proof["checks"])


@pytest.mark.asyncio
async def test_a_webhook_delivered_twice_makes_one_proof(client, fake_db, inbox):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    email_id = str(uuid.uuid4())
    for _ in range(2):
        await inbox.reply(invoice, files=[pdf(RECEIPT)], email_id=email_id)
    assert len(await proofs(client, invoice, headers)) == 1 and len(inbox.read) == 1


@pytest.mark.asyncio
async def test_a_scan_or_a_failed_model_call_is_shown_unchecked(client, fake_db, inbox):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    await inbox.reply(invoice, "", files=[pdf([])])  # no text in it
    [proof] = await proofs(client, invoice, headers)
    assert proof["verdict"] == "unreadable" and proof["files"][0]["available"] and inbox.read == []

    inbox.answer = TimeoutError("provider down")
    await inbox.reply(invoice, files=[pdf(RECEIPT)])
    assert (await proofs(client, invoice, headers))[0]["verdict"] == "unreadable"
    assert fake_db.invoices[invoice["id"]]["status"] == "active"


@pytest.mark.asyncio
async def test_a_file_that_only_claims_to_be_a_pdf_is_not_kept(client, fake_db, inbox):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    await inbox.reply(invoice, "", files=[b"<script>alert(1)</script>"])
    [proof] = await proofs(client, invoice, headers)
    assert proof["files"][0]["available"] is False and fake_db.storage == {}


@pytest.mark.asyncio
async def test_a_stranger_with_the_reply_address_gets_nothing_read(client, fake_db, inbox):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    assert await inbox.reply(invoice, files=[pdf(RECEIPT)], sender="mallory@evil.example") == "stored_unverified"
    assert await proofs(client, invoice, headers) == [] and inbox.read == []


@pytest.mark.asyncio
async def test_only_the_owner_can_see_or_decide(client, fake_db, inbox):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    await inbox.reply(invoice, files=[pdf(RECEIPT)])
    [proof] = await proofs(client, invoice, headers)
    base = f"/api/invoices/{invoice['id']}/payment-proofs"
    stranger = signed_in(fake_db, "user-2")
    mine = await create_invoice(client, stranger, invoice_id="INV-X")

    assert (await client.get(base, headers=stranger)).status_code == 404
    for action in ("settle", "record-payment", "dismiss"):
        assert (await client.post(f"{base}/{proof['id']}/{action}", headers=stranger)).status_code == 404
        # nor through an invoice of their own
        own = f"/api/invoices/{mine['id']}/payment-proofs/{proof['id']}/{action}"
        assert (await client.post(own, headers=stranger)).status_code == 404
    assert (await client.get(f"{base}/{proof['id']}/files/0", headers=stranger)).status_code == 404
    assert (await client.post(f"/api/invoices/{invoice['id']}/reopen", headers=stranger)).status_code == 404

    link = await client.get(f"{base}/{proof['id']}/files/0", headers=headers)
    assert link.json()["url"].startswith("https://storage.example/invoice-files/proofs/user-1/")
    assert (await client.get(f"{base}/{proof['id']}/files/7", headers=headers)).status_code == 404
    assert "path" not in json.dumps(proof) and "sha256" not in json.dumps(proof)


@pytest.mark.asyncio
async def test_dismissing_changes_nothing_on_the_invoice(client, fake_db, inbox):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    await inbox.reply(invoice, files=[pdf(RECEIPT)])
    [proof] = await proofs(client, invoice, headers)
    before = dict(fake_db.invoices[invoice["id"]])
    base = f"/api/invoices/{invoice['id']}/payment-proofs/{proof['id']}"
    assert (await client.post(f"{base}/dismiss", headers=headers)).status_code == 200
    assert fake_db.invoices[invoice["id"]] == before
    assert (await client.post(f"{base}/settle", headers=headers)).status_code == 409
    listed = (await client.get("/api/invoices", headers=headers)).json()[0]
    assert listed["payment_proof_waiting"] is False


@pytest.mark.asyncio
async def test_undoing_a_settlement_restores_the_invoice(client, fake_db, inbox):
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    fake_db.invoices[invoice["id"]].update(status="pending", follow_up_date="2026-12-30", amount_paid=50)
    await inbox.reply(invoice, files=[pdf(RECEIPT)])
    [proof] = await proofs(client, invoice, headers)
    await client.post(f"/api/invoices/{invoice['id']}/payment-proofs/{proof['id']}/settle", headers=headers)

    for _ in range(2):  # a second tap is harmless
        r = await client.post(f"/api/invoices/{invoice['id']}/reopen", headers=headers)
        assert r.status_code == 200
    assert r.json()["invoice"]["status"] == "pending" and r.json()["invoice"]["amount_paid"] == 50
    assert [c["type"] for c in fake_db.communications].count("invoice_reopened") == 1
    assert (await proofs(client, invoice, headers))[0]["status"] == "undone"


@pytest.mark.asyncio
async def test_an_invoice_covered_by_recorded_payments_cannot_be_reopened(client, fake_db, fake_agent):  # noqa: F811
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    row = fake_db.invoices[invoice["id"]]
    row.update(status="paid", amount_paid=row["invoice_amount"])
    r = await client.post(f"/api/invoices/{invoice['id']}/reopen", headers=headers)
    assert r.status_code == 409 and row["status"] == "paid"


@pytest.mark.asyncio
async def test_without_the_table_replies_and_the_dashboard_still_work(client, fake_db, inbox):
    """Code can go live before the database step."""
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    fake_db.down_tables.add("payment_proofs")
    assert await inbox.reply(invoice, files=[pdf(RECEIPT)]) == "stored"
    assert len(inbox.agent_runs) == 1
    assert (await client.get("/api/invoices", headers=headers)).status_code == 200
    settled = await client.post(f"/api/invoices/{invoice['id']}/settle", headers=headers)
    assert settled.json()["invoice"]["status"] == "paid"
    assert (await client.post(f"/api/invoices/{invoice['id']}/reopen", headers=headers)).status_code == 200


@pytest.mark.asyncio
async def test_a_waiting_reminder_is_closed_and_the_chat_still_works(client, fake_db, api, monkeypatch, sent):  # noqa: F811
    """With the real agent graph: the old draft can't be sent after the client shows a payment."""
    from src.agent import build_agent
    model = ScriptedModel(replies=[tool_call("draft_polite_reminder")])
    monkeypatch.setattr(api.deps, "agent", build_agent(model, MemorySaver()))
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    chat = {"thread_id": f"invoice-{invoice['id']}", "message": "Draft a reminder"}
    assert (await client.post("/api/chat", headers=headers, json=chat)).json()["interrupt"]

    box = Inbox(client, api, monkeypatch)
    await box.reply(invoice, "Paid, ref TXN-88213", files=[pdf(RECEIPT)])

    history = (await client.get(f"/api/invoices/{invoice['id']}/history", headers=headers)).json()
    assert history["interrupt"] is None
    assert "draft_withdrawn" in [c["type"] for c in fake_db.communications]  # and the owner is told
    model.replies = [tool_call("escalate_dispute")]  # what a run started by a late tap could do
    await client.post(f"/api/invoices/{invoice['id']}/resume", headers=headers, json={"decision": "approve"})
    assert sent == [] and len(model.replies) == 1  # nothing sent, and the agent didn't run
    model.replies = []
    r = await client.post("/api/chat", headers=headers, json={**chat, "message": "What did they send?"})
    assert r.status_code == 200 and r.json()["messages"][-1]["content"] == "Okay."
    [proof] = await proofs(client, invoice, headers)
    assert proof["status"] == "waiting"


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", [{"amount": None}, {"currency": "INR"}])
async def test_unclear_or_mismatched_details_keep_the_waiting_reminder(
        client, fake_db, api, monkeypatch, sent, answer):  # noqa: F811
    from src.agent import build_agent
    model = ScriptedModel(replies=[tool_call("draft_polite_reminder")])
    monkeypatch.setattr(api.deps, "agent", build_agent(model, MemorySaver()))
    headers = signed_in(fake_db)
    invoice = await create_invoice(client, headers)
    chat = {"thread_id": f"invoice-{invoice['id']}", "message": "Draft a reminder"}
    before = (await client.post("/api/chat", headers=headers, json=chat)).json()["interrupt"]

    box = Inbox(client, api, monkeypatch)
    box.answer = claim(**answer)
    await box.reply(invoice, "Paid, ref TXN-88213", files=[pdf(RECEIPT)])

    history = (await client.get(f"/api/invoices/{invoice['id']}/history", headers=headers)).json()
    assert history["interrupt"]["tool"] == before["tool"] == "draft_polite_reminder"
    assert [p["status"] for p in await proofs(client, invoice, headers)] == ["waiting"]
    assert "draft_withdrawn" not in [c["type"] for c in fake_db.communications]


@pytest.mark.parametrize("url", ["http://cdn.resend.app/x", "https://evil.example/x", "https://notresend.app/x",
                                 "file:///etc/passwd", "", None])
def test_attachments_only_come_from_resend(url):
    from src.services.resend_inbound import _attachment_url
    with pytest.raises(ValueError):
        _attachment_url(url)
    assert _attachment_url("https://cdn.resend.app/a?signature=1")


def test_attachment_ids_and_sizes_are_checked(monkeypatch):
    import io

    from src.services import resend_inbound
    seen = []

    def urlopen(request, timeout):
        seen.append((request.full_url, request.get_header("Authorization")))
        first = "api.resend.com" in request.full_url
        return io.BytesIO(json.dumps({"download_url": "https://cdn.resend.app/f"}).encode() if first else b"12345")

    monkeypatch.setattr(resend_inbound.urllib.request, "urlopen", urlopen)
    monkeypatch.setenv("RESEND_API_KEY", "key")
    ids = ("4ef9a417-02e9-4d39-ad75-9611e0fcc33c", "2a0c9ce0-3112-4728-976e-47ddcd16a318")
    assert resend_inbound.fetch_attachment(*ids, 5) == b"12345"
    assert [auth for _, auth in seen] == ["Bearer key", None]  # the key never goes to the file host
    with pytest.raises(ValueError):
        resend_inbound.fetch_attachment(*ids, 4)
    with pytest.raises(ValueError):
        resend_inbound.fetch_attachment(ids[0], "../../domains", 5)
