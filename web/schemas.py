"""Request bodies the API accepts. Validation here is part of the API contract."""
from datetime import date
from typing import Optional

from pydantic import BaseModel, Field, model_validator


class ChatRequest(BaseModel):
    thread_id: str
    message: str


class InvoiceCreateRequest(BaseModel):
    # Trimmed, so "INV-1 " can't become a second invoice next to "INV-1".
    model_config = {"str_strip_whitespace": True}

    invoice_id: str = Field(min_length=1, max_length=300)
    client_name: str = Field(min_length=1, max_length=200)
    client_email: str = Field(min_length=1, max_length=254)
    invoice_amount: float = Field(gt=0, allow_inf_nan=False)
    # Send due_date. days_overdue alone is still accepted from older clients.
    due_date: Optional[date] = None
    days_overdue: Optional[int] = Field(default=None, ge=0)
    jurisdiction: str
    amount_paid: float = Field(default=0, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def _needs_a_due_date(self):
        if self.due_date is None and self.days_overdue is None:
            raise ValueError("due_date is required")
        return self


class InvoiceUploadMetadata(InvoiceCreateRequest):
    pass


class ResumeRequest(BaseModel):
    decision: str  # "approve", "reject", "edit"
    message: Optional[str] = None
    edited_action: Optional[dict] = None
    # With "approve" on mark_invoice_pending: the date to save instead of the proposed one.
    follow_up_date: Optional[date] = None


class UpdateDetailsRequest(BaseModel):
    client_name: Optional[str] = None
    client_email: Optional[str] = None


class UpdateSenderRequest(BaseModel):
    freelancer_name: Optional[str] = None
    freelancer_email: Optional[str] = None
    business_name: Optional[str] = None


class GoogleCallbackRequest(BaseModel):
    code: str


class SenderProfilePayload(BaseModel):
    """Pydantic schema for the per-user sender profile used by generated invoices."""
    model_config = {"extra": "forbid"}

    business_name: Optional[str] = None
    your_name: Optional[str] = None
    your_email: Optional[str] = None
    address: Optional[str] = None
    logo_url: Optional[str] = None
    tax_id: Optional[str] = None


class SummaryRefreshRequest(BaseModel):
    model_config = {"extra": "forbid"}


class GenerateInvoicePayload(BaseModel):
    """Schema for creating a generated invoice from an already-uploaded PDF."""
    model_config = {"extra": "forbid", "str_strip_whitespace": True}

    invoice_id: str = Field(min_length=1, max_length=300)
    client_name: str = Field(min_length=1, max_length=200)
    client_email: str = Field(min_length=1, max_length=254)
    invoice_amount_cents: int = Field(gt=0)
    due_date: str  # yyyy-mm-dd
    jurisdiction: Optional[str] = None
    storage_path: str
    file_name: str
    file_size: int
