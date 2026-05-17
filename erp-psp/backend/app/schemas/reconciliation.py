from __future__ import annotations

from datetime import date as DateType, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


BankCode = Literal["VCB", "CTB", "BINANCE"]
ResolveAction = Literal["accept", "reject", "manual"]
ReconStatus = Literal["MATCHED", "PARTIAL", "UNMATCHED", "DUPLICATE", "EXCEPTION", "RESOLVED", "PENDING", "PENDING_MANUAL"]


class IngestResult(BaseModel):
    bank_code: BankCode
    rows_imported: int
    rows_skipped: int
    file_path: str


class ReconciliationSummary(BaseModel):
    matched: int
    partial: int
    unmatched: int
    total: int
    run_at: datetime


class ReconciliationStatusSummary(BaseModel):
    matched: int
    partial: int
    unmatched: int
    pending_manual: int = 0
    exception: int = 0
    duplicate: int = 0
    total: int
    run_at: datetime


class ReconciliationResult(BaseModel):
    id: UUID
    transaction_id: UUID | None
    statement_id: UUID
    match_type: ReconStatus
    difference_amount: Decimal
    difference_reason: str | None = None
    match_reason: str | None = None
    confidence: float | None = None
    adjustment_journal_entry_id: UUID | None = None
    resolved_by: str | None = None
    assigned_to: str | None = None
    resolved_at: datetime | None = None
    created_at: datetime
    txn_ref: str | None = None
    date: DateType | None = None
    amount: Decimal | None = None
    currency: str | None = None
    bank: str | None = None
    description: str | None = None


class ReconciliationRunRequest(BaseModel):
    from_date: DateType
    to_date: DateType
    bank_code: BankCode


class ResolveReconciliationRequest(BaseModel):
    action: ResolveAction
    # Fix: resolved_by removed — derived from the authenticated JWT token so the
    # audit trail cannot be spoofed by a client-supplied value.


class ReconciliationEvent(BaseModel):
    summary: ReconciliationSummary
