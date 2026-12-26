"""Payment details a client sent: read them, open a PDF, and decide.

Only these routes, called by the invoice's owner, turn a proof into a payment.
"""
from fastapi import APIRouter, Depends, HTTPException

from src.usecases.invoices import CannotReopen
from src.usecases.payment_proofs import PaymentProofUseCases, ProofAlreadyDecided, ProofNotFound
from web.identity import Caller

NOT_FOUND = "These payment details were not found."


def create_payment_proofs_router(*, payment_proofs: PaymentProofUseCases, caller_dependency) -> APIRouter:
    router = APIRouter()

    def decide(action, *args) -> dict:
        try:
            return action(*args)
        except ProofNotFound as exc:
            raise HTTPException(status_code=404, detail=NOT_FOUND) from exc
        except (ProofAlreadyDecided, CannotReopen) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.get("/api/invoices/{invoice_id}/payment-proofs")
    def list_payment_proofs(invoice_id: str, caller: Caller = Depends(caller_dependency)):
        """Payment details the client sent for this invoice, newest first."""
        caller.authorize(invoice_id)
        return {"proofs": payment_proofs.list_for_invoice(invoice_id)}

    @router.get("/api/invoices/{invoice_id}/payment-proofs/{proof_id}/files/{index}")
    def get_payment_proof_file(invoice_id: str, proof_id: str, index: int, caller: Caller = Depends(caller_dependency)):
        """A link to a PDF the client sent. It works for a few minutes."""
        caller.authorize(invoice_id)
        return {"url": decide(payment_proofs.file_link, invoice_id, proof_id, index)}

    @router.post("/api/invoices/{invoice_id}/payment-proofs/{proof_id}/settle")
    def settle_on_payment_proof(invoice_id: str, proof_id: str, caller: Caller = Depends(caller_dependency)):
        """The owner confirms the money arrived: settle the invoice with this evidence."""
        invoice = caller.authorize(invoice_id)
        return {"invoice": decide(payment_proofs.settle, invoice, proof_id)}

    @router.post("/api/invoices/{invoice_id}/payment-proofs/{proof_id}/record-payment")
    def record_payment_from_proof(invoice_id: str, proof_id: str, caller: Caller = Depends(caller_dependency)):
        """The owner confirms a part payment arrived: record it and keep chasing the rest."""
        invoice = caller.authorize(invoice_id)
        return {"invoice": decide(payment_proofs.record_partial, invoice, proof_id)}

    @router.post("/api/invoices/{invoice_id}/payment-proofs/{proof_id}/dismiss")
    def dismiss_payment_proof(invoice_id: str, proof_id: str, caller: Caller = Depends(caller_dependency)):
        """The owner says this isn't a payment. The invoice doesn't change."""
        caller.authorize(invoice_id)
        decide(payment_proofs.dismiss, invoice_id, proof_id)
        return {"status": "dismissed"}

    @router.post("/api/invoices/{invoice_id}/reopen")
    def reopen_invoice(invoice_id: str, caller: Caller = Depends(caller_dependency)):
        """Undo a settlement."""
        invoice = caller.authorize(invoice_id)
        return {"invoice": decide(payment_proofs.reopen, invoice)}

    return router
