from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field


class RiskPolicyConfig(BaseModel):
    version: int
    low_max: float = Field(ge=0, le=1)
    medium_max: float = Field(ge=0, le=1)
    high_max: float = Field(ge=0, le=1)
    medium_sla_hours: int = Field(ge=1)
    high_sla_hours: int = Field(ge=1)
    critical_sla_hours: int = Field(ge=1)
    unmatched_recon_sla_hours: int = Field(ge=1)
    updated_by: str
    updated_at: datetime


class RiskPolicyUpdateRequest(BaseModel):
    low_max: float = Field(ge=0, le=1)
    medium_max: float = Field(ge=0, le=1)
    high_max: float = Field(ge=0, le=1)
    medium_sla_hours: int = Field(ge=1)
    high_sla_hours: int = Field(ge=1)
    critical_sla_hours: int = Field(ge=1)
    unmatched_recon_sla_hours: int = Field(ge=1)


class ReconciliationToleranceUpdateRequest(BaseModel):
    bank_code: str | None = None
    channel: str | None = None
    currency: str | None = None
    tolerance_pct: Decimal = Field(gt=0)
    date_tolerance_days: int = Field(ge=0, le=30)


class DecisionOverrideCreateRequest(BaseModel):
    action: Literal["APPROVE", "BLOCK", "HOLD", "CLEAR"]
    reason: str = Field(min_length=5)
    scope: Literal["RISK_DECISION", "COMPLIANCE_DECISION"] = "RISK_DECISION"


class DecisionOverrideApprovalRequest(BaseModel):
    reason: str = Field(min_length=5)


class DecisionOverrideRow(BaseModel):
    id: str
    entity_type: str
    entity_id: str
    override_scope: str
    action: str
    requested_by: str
    request_reason: str
    requires_second_approval: bool
    status: str
    approved_by: str | None = None
    approval_reason: str | None = None
    created_at: datetime
    approved_at: datetime | None = None


class ReportSignoffRequest(BaseModel):
    report_type: Literal["RECONCILIATION_SUMMARY", "STR_REPORT", "PERIOD_CLOSE_REPORT"]
    report_ref: str
    reason: str | None = None
    payload: dict[str, Any] | None = None


class ReportSignoffRow(BaseModel):
    id: str
    report_type: str
    report_ref: str
    signed_off_by: str
    reason: str | None
    created_at: datetime


class MasterDataApprovalRequestCreate(BaseModel):
    entity_type: Literal["BLACKLIST_ENTRY", "APPROVAL_THRESHOLD", "FX_RATE"]
    action: Literal["CREATE", "UPDATE", "DEACTIVATE"]
    payload: dict[str, Any]
    reason: str = Field(min_length=5)


class MasterDataApprovalDecisionRequest(BaseModel):
    reason: str = Field(min_length=5)


class MasterDataApprovalRow(BaseModel):
    id: str
    entity_type: str
    action: str
    status: str
    requested_by: str
    approved_by: str | None = None
    rejected_by: str | None = None
    reason: str
    requested_at: datetime
    decided_at: datetime | None = None


class ApprovalThresholdRequest(BaseModel):
    entity_type: Literal["JOURNAL_ENTRY", "BILL_PAYMENT", "RECON_ADJUSTMENT"]
    currency: str = "VND"
    auto_approve_limit: Decimal = Field(ge=0)
    accountant_limit: Decimal = Field(ge=0)
    chief_accountant_limit: Decimal = Field(ge=0)
    cfo_required_above: Decimal = Field(ge=0)


class FxRateApprovalPayload(BaseModel):
    rate_date: date
    from_currency: str
    to_currency: str = "VND"
    rate: Decimal = Field(gt=0)
    source: str = "MANUAL"
