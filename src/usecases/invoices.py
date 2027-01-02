"""Invoice use cases: create, list, files, generated invoices, details, settle.

Stores and the agent session are injected (see src/ports.py), so these run
with in-memory fakes in tests/test_invoice_usecases.py. The rules come from
src/domain/invoice.py; HTTP status codes are the router's business.
"""
import logging
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

from src.domain.invoice import (
    build_invoice_storage_id,
    clean_client_details,
    compute_balance,
    days_overdue,
    escalation_target,
    invoice_state,
    is_escalation_level,
    parse_public_invoice_id,
)
from src.ports import (
    AgentSession,
    CommunicationLog,
    ConversationStoreUnavailable,
    InvoiceStore,
    PaymentProofStore,
)

logger = logging.getLogger("invoicechaser")

INITIALIZATION_ERROR = "The dispute was created, but the AI chat state could not be initialized yet."
NO_COMMUNICATIONS = {"communication_count": 0, "outbound_count": 0, "last_communication_direction": None}


class InvoiceExists(ValueError):
    """The caller already has an invoice with this number."""


class InvalidStoragePath(ValueError):
    """A generated invoice points at a file outside the caller's own folder. args[0] is that folder."""


class CannotReopen(ValueError):
    """Nothing would be owed on the reopened invoice, or it isn't settled."""


class InvalidDueDate(ValueError):
    """A generated invoice's due date isn't YYYY-MM-DD."""


def safe_filename(filename: str) -> str:
    base = filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    return cleaned or "invoice"


def present_invoice(invoice: dict | None, today: date | None = None) -> dict | None:
    """Add the user-facing invoice number, balance and current days overdue to invoice payloads."""
    if not invoice:
        return None

    payload = dict(invoice)
    payload["invoice_id"] = parse_public_invoice_id(payload["id"])
    payload["amount_paid"] = float(payload.get("amount_paid", 0) or 0)
    payload["invoice_amount"] = float(payload.get("invoice_amount", 0) or 0)
    payload["days_overdue"] = days_overdue(payload, today)
    payload["balance_due"] = compute_balance(payload["invoice_amount"], payload["amount_paid"])
    return payload


APPROVAL_UNKNOWN = object()


class InvoiceUseCases:
    def __init__(self, invoices: InvoiceStore, communications: CommunicationLog, sessions: AgentSession,
                 proofs: PaymentProofStore | None = None):
        self._invoices = invoices
        self._communications = communications
        self._sessions = sessions
        self._proofs = proofs

    def exists(self, user_id: str, public_id: str) -> bool:
        return bool(self._invoices.get_invoice(build_invoice_storage_id(user_id, public_id)))

    def create(self, user_id: str, fields: dict, *, file_metadata: dict | None = None) -> dict:
        """Save the invoice and start its agent conversation at the Friendly level.

        Raises InvoiceExists. If the agent state can't be written, the invoice
        is still kept and the result carries an initialization_error.
        """
        storage_id = build_invoice_storage_id(user_id, fields["invoice_id"])
        if self._invoices.get_invoice(storage_id):
            raise InvoiceExists(fields["invoice_id"])

        balance_due = compute_balance(fields["invoice_amount"], fields["amount_paid"])
        due_date = fields.get("due_date")
        due_date = due_date.isoformat() if due_date else None
        overdue = days_overdue({"due_date": due_date, "days_overdue": fields.get("days_overdue")})
        file_metadata = file_metadata or {}
        invoice = present_invoice(self._invoices.create_invoice(
            invoice_id=storage_id,
            user_id=user_id,
            client_name=fields["client_name"],
            client_email=fields["client_email"],
            invoice_amount=fields["invoice_amount"],
            amount_paid=fields["amount_paid"],
            days_overdue=overdue,
            due_date=due_date,
            jurisdiction=fields["jurisdiction"],
            status="paid" if balance_due <= 0 else "active",
            invoice_file_path=file_metadata.get("path"),
            invoice_file_name=file_metadata.get("name"),
            invoice_file_mime=file_metadata.get("mime"),
            invoice_file_size=file_metadata.get("size"),
        ))
        initial_state = {
            "client_name": fields["client_name"],
            "client_email": fields["client_email"],
            "invoice_id": fields["invoice_id"],
            "invoice_amount": fields["invoice_amount"],
            "amount_paid": fields["amount_paid"],
            "balance_due": balance_due,
            "days_overdue": overdue,
            "due_date": due_date or "",
            "jurisdiction": fields["jurisdiction"],
            "escalation_level": 1,
            "status": "paid" if balance_due <= 0 else "active",
            "communication_history": [],
        }
        result = {"invoice": invoice, "messages": [], "interrupt": None, "state": initial_state}
        try:
            self._sessions.update_state(storage_id, initial_state)
        except Exception:
            logger.exception("Failed to initialize agent state for invoice %s", storage_id)
            return {**result, "initialization_error": INITIALIZATION_ERROR}
        invoice["communication_history"] = []
        return result

    def store_file(self, bucket: str, prefix: str, filename: str, content: bytes, content_type: str | None) -> dict:
        """Store an uploaded file under prefix/<random>/<safe name>. Returns its metadata."""
        name = safe_filename(filename)
        object_path = f"{prefix}/{uuid.uuid4().hex}/{name}"
        path = self._invoices.upload_invoice_file(bucket, object_path, content, content_type)
        return {"path": path, "name": name, "mime": content_type, "size": len(content)}

    def create_generated(self, user_id: str, fields: dict, *, today: date) -> dict:
        """Save an invoice for a PDF the caller already uploaded. The agent starts when chat opens.

        Raises InvalidStoragePath, InvoiceExists or InvalidDueDate, checked in that order.
        """
        import posixpath
        # normpath collapses '..' and '//' BEFORE the prefix check: a raw
        # startswith would accept "generated/{user}/../victim/foo.pdf" and let
        # an attacker register a row pointing at someone else's file.
        prefix = f"generated/{user_id}/"
        normalized = posixpath.normpath(fields["storage_path"])
        if not normalized.startswith(prefix) or ".." in normalized.split("/"):
            raise InvalidStoragePath(prefix)

        storage_id = build_invoice_storage_id(user_id, fields["invoice_id"])
        if self._invoices.get_invoice(storage_id):
            raise InvoiceExists(fields["invoice_id"])

        try:
            due = datetime.strptime(fields["due_date"], "%Y-%m-%d").date()
        except ValueError as exc:
            raise InvalidDueDate(fields["due_date"]) from exc

        invoice = self._invoices.create_invoice(
            invoice_id=storage_id,
            user_id=user_id,
            client_name=fields["client_name"],
            client_email=fields["client_email"],
            invoice_amount=fields["invoice_amount_cents"] / 100,
            amount_paid=0,
            days_overdue=max(0, (today - due).days),  # not due yet is not overdue
            due_date=due.isoformat(),
            jurisdiction=fields["jurisdiction"],
            status="active",
            invoice_file_path=fields["storage_path"],
            invoice_file_name=fields["file_name"],
            invoice_file_mime="application/pdf",
            invoice_file_size=fields["file_size"],
        )
        return present_invoice(invoice, today)

    def list_for_user(self, user_id: str) -> list[dict]:
        """The user's invoices with message counts and any draft waiting for approval."""
        invoices = self._invoices.get_invoices_by_user(user_id)
        # Aggregate metadata only; email bodies require an explicit history request.
        overviews = self._communications.get_communication_overviews([row["id"] for row in invoices])
        for row in invoices:
            row["communication_history"] = []
            row.update(overviews.get(row["id"], NO_COMMUNICATIONS))
        presented = [present_invoice(row) for row in invoices]
        open_ids = [row["id"] for row in presented if row.get("status") != "paid"]
        with ThreadPoolExecutor(max_workers=8) as pool:
            actions = dict(zip(open_ids, pool.map(self.pending_approval_action, open_ids)))
        proofs = self._waiting_proofs(open_ids)
        for row in presented:
            action = actions.get(row["id"])
            unknown = action is APPROVAL_UNKNOWN
            row["pending_action"] = None if unknown else action
            row["awaiting_approval"] = None if unknown else action is not None
            row["payment_proof_waiting"] = row["id"] in proofs
        return presented

    def _waiting_proofs(self, invoice_ids: list[str]) -> set[str]:
        """Invoices with payment details for the owner to decide on. The list loads without them."""
        if self._proofs is None or not invoice_ids:
            return set()
        try:
            return self._proofs.invoices_with_waiting_proof(invoice_ids)
        except Exception:
            logger.exception("Could not read waiting payment proofs")
            return set()

    def pending_approval_action(self, invoice_id: str):
        """The tool name of a draft waiting for the user's approval, if any.

        APPROVAL_UNKNOWN when saved conversations can't be read right now.
        """
        try:
            pending = self._sessions.pending(invoice_id)
        except ConversationStoreUnavailable:
            return APPROVAL_UNKNOWN
        except Exception:
            logger.exception("Could not read agent state for invoice %s", invoice_id)
            return None
        return pending.action.get("name") if pending is not None else None

    def update_client_details(self, invoice_id: str, updates: dict):
        """Save the client's name and email and tell the agent. Returns the agent's state values.

        Raises InvalidClientDetails, saving nothing, if either value is unusable.
        """
        saved = clean_client_details(updates)
        if saved:
            self._invoices.update_invoice(invoice_id, **saved)
        try:
            self._sessions.update_state(invoice_id, saved)
            return self._sessions.get_state(invoice_id).values
        except ConversationStoreUnavailable:
            # Saved on the invoice; the next chat message syncs it to the agent.
            return invoice_state(self._invoices.get_invoice(invoice_id))

    def update_sender(self, invoice_id: str, updates: dict) -> None:
        if updates:
            self._invoices.update_invoice(invoice_id, **updates)

    def settle(self, invoice_id: str, user_id: str | None, *, evidence: str | None = None) -> dict:
        """Mark the invoice paid and log it, exactly once, then tell the agent. Returns the invoice.

        *evidence* describes the client's payment details, when the owner settled on them.
        """
        if self._invoices.mark_invoice_settled(invoice_id):
            self._communications.add_communication(
                invoice_id=invoice_id,
                comm_type="invoice_settled",
                subject="Marked as settled",
                content="Marked as settled. The agent will take no further action on this invoice."
                        + (f" The owner approved the client's payment details: {evidence}." if evidence else ""),
                direction="internal",
                user_id=user_id,
            )
            self.sync_session(invoice_id)
        return self._presented(invoice_id)

    def record_payment(self, invoice_id: str, user_id: str | None, amount: float, *, evidence: str) -> dict:
        """Add a part payment the owner approved. The invoice is settled if it covers the rest."""
        invoice = self._invoices.get_invoice(invoice_id)
        if invoice and invoice.get("status") != "paid":
            paid = min(float(invoice["invoice_amount"]), float(invoice.get("amount_paid") or 0) + amount)
            self._invoices.update_invoice(invoice_id, only_if_unpaid=True, amount_paid=round(paid, 2))
            self._communications.add_communication(
                invoice_id=invoice_id,
                comm_type="payment_recorded",
                subject=f"Recorded a payment of ${amount:,.2f}",
                content=f"The owner approved the client's payment details: {evidence}.",
                direction="internal",
                user_id=user_id,
            )
            self.sync_session(invoice_id)
        return self._presented(invoice_id)

    def reopen(self, invoice_id: str, user_id: str | None) -> dict:
        """Undo a settlement: the chase can go on from where it was. Returns the invoice.

        Raises CannotReopen if the recorded payments cover the whole invoice:
        settling leaves those alone, so there is nothing to undo.
        """
        invoice = self._invoices.get_invoice(invoice_id)
        if compute_balance(invoice["invoice_amount"], invoice.get("amount_paid") or 0) <= 0:
            raise CannotReopen("The recorded payments cover this whole invoice, so there is nothing left to chase.")
        # The promised date survives settling, and is only ever set with "pending".
        status = "pending" if invoice.get("follow_up_date") else "active"
        if self._invoices.mark_invoice_reopened(invoice_id, status):
            self._communications.add_communication(
                invoice_id=invoice_id,
                comm_type="invoice_reopened",
                subject="Reopened",
                content="The owner undid the settlement. The invoice is not paid and the balance is owed again.",
                direction="internal",
                user_id=user_id,
            )
            self.sync_session(invoice_id)
        return self._presented(invoice_id)

    def _presented(self, invoice_id: str) -> dict:
        updated = self._invoices.get_invoice(invoice_id)
        updated["communication_history"] = []
        return present_invoice(updated)

    def set_escalation_level(self, invoice_id: str, new_level) -> bool:
        """Raise the invoice's escalation level. Never lowers it. Returns True if it changed."""
        if not is_escalation_level(new_level):
            return False
        invoice = self._invoices.get_invoice(invoice_id)
        if not invoice:
            return False
        target = escalation_target(int(invoice.get("escalation_level") or 0), new_level)
        if target is None:
            return False
        self._invoices.update_invoice(invoice_id, escalation_level=target)
        return True

    def sync_session(self, invoice_id: str) -> dict | None:
        """Copy the saved invoice into the agent's state. Returns that state, or None if the invoice is gone.

        A failed write is logged, not raised: the database stays the source of truth.
        """
        invoice = self._invoices.get_invoice(invoice_id)
        if not invoice:
            return None
        persisted_state = invoice_state(invoice)
        try:
            read = self._sessions.read_before_sync(invoice_id, persisted_state)
            if read.sync_error is not None:
                raise read.sync_error
        except Exception:
            logger.exception("Failed to sync agent state for invoice %s", invoice_id)
        return persisted_state
