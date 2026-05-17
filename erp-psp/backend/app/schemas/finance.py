from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class InvoiceCreate(BaseModel):
    merchant_id: str
    amount: Decimal
    currency: str = "VND"
    due_date: date
    description: str
    line_items: list[dict[str, Any]] = Field(default_factory=list)


class Invoice(InvoiceCreate):
    id: UUID
    status: Literal["DRAFT", "POSTED", "PARTIAL", "PAID", "OVERDUE", "CANCELLED"]
    created_at: datetime
    paid_at: datetime | None = None
    payment_ref: str | None = None


class BillCreate(BaseModel):
    vendor_id: str
    vendor_name: str
    amount: Decimal
    currency: str = "VND"
    due_date: date
    bill_ref: str
    category: str


class Bill(BillCreate):
    id: UUID
    status: Literal["DRAFT", "APPROVED", "POSTED", "PARTIAL", "PAID", "CANCELLED"]
    created_by: str | None = None
    approved_by: str | None = None
    approved_at: datetime | None = None
    paid_by: str | None = None
    paid_at: datetime | None = None


class AgingBucket(BaseModel):
    label: str
    min_days: int | None
    max_days: int | None
    count: int
    total_amount: Decimal


class AgingReport(BaseModel):
    as_of: date
    buckets: list[AgingBucket]


class ForecastDay(BaseModel):
    date: date
    expected_outflow: Decimal


class PaymentForecast(BaseModel):
    days: int
    items: list[ForecastDay]


class MarkInvoicePaidRequest(BaseModel):
    payment_ref: str
    # Fix: paid_by removed — derived from the authenticated JWT token so the
    # audit trail cannot be spoofed by a client-supplied value.


class ApproveBillRequest(BaseModel):
    pass  # Fix: approver_id removed — derived from the authenticated JWT token.


class MarkBillPaidRequest(BaseModel):
    pass  # Fix: paid_by removed — derived from the authenticated JWT token.


class ReceiptRequest(BaseModel):
    payment_ref: str
    amount: Decimal | None = None
    clearing_type: Literal["FULL", "PARTIAL", "RESIDUAL"] = "FULL"


class BillPaymentRequest(BaseModel):
    amount: Decimal | None = None
    clearing_type: Literal["FULL", "PARTIAL", "RESIDUAL"] = "FULL"


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
