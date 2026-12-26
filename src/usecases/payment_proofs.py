"""Payment details a client sent, kept as evidence for the owner's decision.

    client reply ──▶ PDFs and email text ──▶ model reads ──▶ rules compare ──▶ saved, waiting
                                                                                  │
                     only the owner: settle / record a part payment / not proof ◀─┘

Nothing here changes an invoice on its own. settle() and record_partial() run
only from the owner's own request.
"""
import hashlib
import logging
import uuid
from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime, timezone

from src.domain import payment_proof as rules
from src.domain.invoice import compute_balance, parse_public_invoice_id
from src.ports import InvoiceStore, PaymentProofStore
from src.usecases.invoices import InvoiceUseCases

logger = logging.getLogger("invoicechaser")

FILE_LINK_SECONDS = 300


class ProofNotFound(LookupError):
    """No such proof or file on this invoice."""


class ProofAlreadyDecided(ValueError):
    """The proof isn't waiting any more, or no longer fits the invoice."""


def _is_pdf(attachment: dict) -> bool:
    return (attachment.get("content_type") or "").split(";")[0].strip().lower() == "application/pdf" \
        or str(attachment.get("filename") or "").lower().endswith(".pdf")


def present_proof(row: dict) -> dict:
    """What the owner sees. Storage paths and hashes stay on the server."""
    claim = row.get("claim") or {}
    return {
        "id": row["id"],
        "status": row["status"],
        "verdict": row["verdict"],
        "checks": row.get("checks") or [],
        **{key: claim.get(key) for key in ("amount", "currency", "paid_on", "reference")},
        "email_subject": row.get("email_subject"),
        "email_text": row.get("email_text"),
        "files": [{"name": f.get("name"), "size": f.get("size"), "available": bool(f.get("path"))}
                  for f in row.get("files") or []],
        "created_at": row.get("created_at"),
        "decided_at": row.get("decided_at"),
    }


class PaymentProofUseCases:
    def __init__(
        self,
        *,
        proofs: PaymentProofStore,
        store: InvoiceStore,
        invoices: InvoiceUseCases,
        fetch_attachment: Callable[[str, str, int], bytes],
        pdf_text: Callable[[bytes], str],
        read_claim: Callable[[str, list[dict]], dict],
        bucket: str,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ):
        self._proofs = proofs
        self._store = store
        self._invoices = invoices
        self._fetch_attachment = fetch_attachment
        self._pdf_text = pdf_text
        self._read_claim = read_claim
        self._bucket = bucket
        self._now = now

    # --- when a client's email arrives -----------------------------------------

    def receive(self, invoice: dict, *, email_id: str | None, subject: str, body: str,
                attachments: list[dict]) -> dict | None:
        """Save the email's payment details as evidence, if it has any.

        Returns the saved proof, or None when there is nothing for the owner to
        decide on. A failure is logged and returns None, so the reply is still
        handled the usual way.
        """
        try:
            return self._receive(invoice, email_id, subject, body, attachments)
        except Exception:
            logger.exception("Could not check payment details for invoice %s", invoice["id"])
            return None

    def _receive(self, invoice, email_id, subject, body, attachments):
        pdfs = [a for a in attachments or [] if _is_pdf(a)]
        email = rules.own_words(body)
        says_paid = rules.mentions_payment(email)
        if not pdfs and not says_paid:
            return None
        earlier = self._proofs.list_user_payment_proofs(invoice["user_id"])
        repeat = next((row for row in earlier if email_id and row.get("email_id") == email_id), None)
        if repeat:  # the webhook was delivered twice
            return repeat

        files = [self._load(email_id, pdf) for pdf in pdfs[:rules.MAX_PDFS]]
        readable = [f for f in files if f["text"]]
        unreadable = len(files) - len(readable) + max(0, len(pdfs) - rules.MAX_PDFS)
        texts = [f["text"] for f in readable]
        claim, verdict, checks = rules.Claim(), None, []
        key = ""
        if readable or says_paid:
            try:
                raw = self._read_claim(email, [{"name": f["name"], "text": f["text"]} for f in readable])
            except Exception as exc:
                logger.warning("Payment details could not be read for invoice %s: %s", invoice["id"], type(exc).__name__)
                raw = None
            if raw is None:
                verdict, checks = (rules.UNREADABLE, rules.unreadable_check()) if files else (None, [])
            else:
                number = parse_public_invoice_id(invoice["id"])
                claim = rules.grounded_claim(raw, "\n".join([email, *texts]), number)
                key = rules.reference_key(claim.reference)
                # "We paid" with no amount, reference or PDF is a message, not evidence.
                if claim.status == rules.COMPLETED and (files or claim.amount is not None or claim.reference):
                    hashes = {f["sha256"] for f in files if f["sha256"]}
                    used = rules.earlier_use(earlier, key, hashes)
                    if used and used["invoice_id"] == invoice["id"] and used["status"] == rules.WAITING:
                        return used  # sent again before the owner decided
                    verdict, checks = rules.assess(
                        claim, invoice, email=email, documents=texts, unreadable=unreadable,
                        used_before=used, today=self._now().date())
        if verdict is None and unreadable and claim.status in ("none", rules.COMPLETED):
            verdict, checks = rules.UNREADABLE, rules.unreadable_check()
        if verdict is None:
            return None

        return self._proofs.add_payment_proof(
            id=uuid.uuid4().hex,
            invoice_id=invoice["id"],
            user_id=invoice["user_id"],
            email_id=email_id,
            email_subject=(subject or "")[:300],
            email_text=email[:2000],
            verdict=verdict,
            status=rules.WAITING,
            claim=asdict(claim),
            checks=checks,
            reference_key=key or None,
            files=[self._keep(invoice, f) for f in files],
        )

    def _load(self, email_id: str | None, attachment: dict) -> dict:
        found = {"name": str(attachment.get("filename") or "attachment.pdf")[:200],
                 "size": attachment.get("size"), "sha256": None, "content": None, "text": ""}
        try:
            content = self._fetch_attachment(email_id, attachment.get("id"), rules.MAX_PDF_BYTES)
        except Exception as exc:
            logger.warning("Could not fetch an attachment of email %s: %s", email_id, type(exc).__name__)
            return found
        if b"%PDF-" not in content[:1024]:
            return found  # not a PDF, whatever its name says: don't keep it
        found.update(content=content, size=len(content), sha256=hashlib.sha256(content).hexdigest())
        try:
            found["text"] = self._pdf_text(content)
        except ValueError:
            pass  # a scan, a password or a broken file: the owner can still open it
        return found

    def _keep(self, invoice: dict, file: dict) -> dict:
        path = None
        if file["content"]:
            try:
                path = self._invoices.store_file(self._bucket, f"proofs/{invoice['user_id']}", file["name"],
                                                 file["content"], "application/pdf")["path"]
            except Exception:
                logger.exception("Could not store a payment proof for invoice %s", invoice["id"])
        return {"name": file["name"], "size": file["size"], "sha256": file["sha256"], "path": path}

    # --- the owner's side --------------------------------------------------------

    def list_for_invoice(self, invoice_id: str) -> list[dict]:
        return [present_proof(row) for row in self._proofs.list_payment_proofs(invoice_id)]

    def file_link(self, invoice_id: str, proof_id: str, index: int) -> str:
        """A short-lived link to a stored PDF, on the storage host rather than ours."""
        files = self._get(invoice_id, proof_id).get("files") or []
        if not 0 <= index < len(files) or not files[index].get("path"):
            raise ProofNotFound(proof_id)
        return self._store.sign_invoice_file(self._bucket, files[index]["path"], FILE_LINK_SECONDS)

    def settle(self, invoice: dict, proof_id: str) -> dict:
        """The owner confirms the payment: the invoice is settled, with this proof as the evidence."""
        proof = self._claim(invoice["id"], proof_id, rules.ACCEPTED)
        try:
            return self._invoices.settle(invoice["id"], invoice.get("user_id"), evidence=self._describe(proof))
        except Exception:
            self._proofs.decide_payment_proof(proof_id, rules.ACCEPTED, rules.WAITING)
            raise

    def record_partial(self, invoice: dict, proof_id: str) -> dict:
        """The owner confirms a part payment. The chase goes on for the rest."""
        proof = self._get(invoice["id"], proof_id)
        amount = (proof.get("claim") or {}).get("amount")
        balance = compute_balance(invoice.get("invoice_amount"), invoice.get("amount_paid"))
        if proof["verdict"] != rules.PARTIAL or not amount or amount > balance:
            raise ProofAlreadyDecided("This payment no longer fits what is owed on the invoice.")
        self._claim(invoice["id"], proof_id, rules.RECORDED)
        try:
            return self._invoices.record_payment(invoice["id"], invoice.get("user_id"), amount,
                                                 evidence=self._describe(proof))
        except Exception:
            self._proofs.decide_payment_proof(proof_id, rules.RECORDED, rules.WAITING)
            raise

    def dismiss(self, invoice_id: str, proof_id: str) -> None:
        self._claim(invoice_id, proof_id, rules.DISMISSED)

    def reopen(self, invoice: dict) -> dict:
        """Undo a settlement. Evidence it was settled on is kept, but no longer counts."""
        reopened = self._invoices.reopen(invoice["id"], invoice.get("user_id"))
        try:
            for row in self._proofs.list_payment_proofs(invoice["id"]):
                if row["status"] == rules.ACCEPTED:
                    self._proofs.decide_payment_proof(row["id"], rules.ACCEPTED, rules.UNDONE)
        except Exception:
            logger.exception("Reopened invoice %s, but its payment proof still says accepted", invoice["id"])
        return reopened

    def _get(self, invoice_id: str, proof_id: str) -> dict:
        proof = self._proofs.get_payment_proof(proof_id)
        if not proof or proof["invoice_id"] != invoice_id:
            raise ProofNotFound(proof_id)
        return proof

    def _claim(self, invoice_id: str, proof_id: str, status: str) -> dict:
        """Take the proof out of waiting, exactly once: two taps can't both count."""
        proof = self._get(invoice_id, proof_id)
        if not self._proofs.decide_payment_proof(proof_id, rules.WAITING, status):
            raise ProofAlreadyDecided("You have already decided on these payment details.")
        return proof

    @staticmethod
    def _describe(proof: dict) -> str:
        claim = proof.get("claim") or {}
        details = [
            f"amount {claim['amount']:.2f} {claim.get('currency') or 'USD'}" if claim.get("amount") else None,
            f"paid on {claim['paid_on']}" if claim.get("paid_on") else None,
            f"reference {claim['reference']}" if claim.get("reference") else None,
            "PDF " + ", ".join(f["name"] for f in proof["files"]) if proof.get("files") else "from the client's email",
        ]
        return "; ".join(d for d in details if d)
