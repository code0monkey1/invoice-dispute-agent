"""Asks a model what a client's email and PDFs say about a payment.

One call with no tools and no access to the conversation. The text is untrusted;
all this can return is the fields below, and src/domain/payment_proof.py keeps
only those it can find in the text.
"""
import json
import os
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

DEFAULT_MODEL = "openai/gpt-oss-20b"
MODEL_TIMEOUT_SECONDS = 15
PROMPT_FILE = Path(__file__).resolve().parents[1] / "prompts" / "v1" / "payment_proof.txt"


class PaymentClaim(BaseModel):
    """What the email and PDFs say about one payment."""
    status: Literal["completed", "scheduled", "failed", "none"]
    amount: Optional[float] = Field(default=None, description="Amount paid, as a plain number")
    currency: Optional[str] = Field(default=None, description="Three-letter code")
    paid_on: Optional[str] = Field(default=None, description="YYYY-MM-DD")
    reference: Optional[str] = Field(default=None, description="Transaction ID, copied exactly")
    invoice_number: Optional[str] = Field(default=None, description="Copied exactly")
    quote: Optional[str] = Field(default=None, description="Exact words that show the payment was made")


def read_payment_proof(email: str, documents: list[dict], model_name: str | None = None) -> dict:
    """*documents* are {"name", "text"}. Raises when the provider fails."""
    from langchain.chat_models import init_chat_model
    from langchain_core.messages import HumanMessage, SystemMessage

    model_name = model_name or os.getenv("PAYMENT_PROOF_MODEL") or DEFAULT_MODEL
    reasoning = {"reasoning_effort": "low"} if "gpt-oss" in model_name else {}
    model = init_chat_model(
        model_name, model_provider="groq",
        temperature=0, timeout=MODEL_TIMEOUT_SECONDS, max_retries=0, max_tokens=1500, **reasoning,
    )
    # JSON strings, so nothing in a PDF can close its own block.
    payload = json.dumps({"client_email": email, "attached_pdfs": documents}, ensure_ascii=False)
    result = model.with_structured_output(PaymentClaim).invoke(
        [SystemMessage(content=PROMPT_FILE.read_text()), HumanMessage(content=payload)])
    if result is None:
        raise ValueError("The model gave no answer")
    return result.model_dump()
