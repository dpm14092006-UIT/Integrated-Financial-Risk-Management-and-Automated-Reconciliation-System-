from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ── JOURNAL LINES ─────────────────────────────────────────────────────────────

class JournalLineCreate(BaseModel):
    entry_id: Optional[UUID] = None
    account_id: UUID
    debit: Decimal = Decimal("0")
    credit: Decimal = Decimal("0")
    currency: str = "VND"
    exchange_rate: Decimal = Decimal("1")
    memo: Optional[str] = None
    source_document_type: Optional[str] = None
    source_document_id: Optional[UUID] = None
    posting_key: Optional[str] = None
    line_item_no: Optional[int] = None
    account_type: Optional[str] = None
    open_item_managed: bool = False
    ledger_code: str = "VAS"
    cost_center_code: Optional[str] = None
    profit_center_code: Optional[str] = None
    internal_order_code: Optional[str] = None
    tax_code: Optional[str] = None


class JournalLine(JournalLineCreate):
    id: UUID
    entry_id: UUID

    model_config = ConfigDict(from_attributes=True)


# ── JOURNAL ENTRY (create / read) ─────────────────────────────────────────────

class JournalEntryCreate(BaseModel):
    """Tạo journal entry — auto-post nếu system entry, ngược lại tạo DRAFT."""
    entry_date: date
    document_date: Optional[date] = None
    posting_date: Optional[date] = None
    reference: Optional[str] = None
    description: str
    created_by: str
    company_code: str = "PSP_VN"
    business_area: str = "PAYMENTS"
    document_type: str = "SA"
    ledger_code: str = "VAS"
    reversal_reason_code: Optional[str] = None
    lines: list[JournalLineCreate]


class JournalEntryDraftCreate(BaseModel):
    """Tạo DRAFT journal entry — bắt buộc đi qua approval workflow."""
    entry_date: date
    document_date: Optional[date] = None
    posting_date: Optional[date] = None
    reference: Optional[str] = None
    description: str
    company_code: str = "PSP_VN"
    business_area: str = "PAYMENTS"
    document_type: str = "SA"
    ledger_code: str = "VAS"
    reversal_reason_code: Optional[str] = None
    lines: list[JournalLineCreate]
    # created_by lấy từ JWT token, không nhận từ body


class JournalEntry(BaseModel):
    id: UUID
    entry_date: date
    document_date: Optional[date] = None
    reference: str
    description: str
    created_by: str
    status: str                             # DRAFT | PENDING_APPROVAL | POSTED | REJECTED | REVERSED
    posting_date: Optional[date] = None
    fiscal_period_id: Optional[UUID] = None
    company_code: str = "PSP_VN"
    business_area: str = "PAYMENTS"
    document_number: Optional[str] = None
    document_type: str = "SA"
    fiscal_year: Optional[int] = None
    ledger_code: str = "VAS"

    # Approval workflow
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None
    rejected_by: Optional[str] = None
    rejection_reason: Optional[str] = None
    approval_level_required: Optional[str] = None  # AUTO | ACCOUNTANT | CHIEF_ACCOUNTANT | CFO

    # Reversing entry
    is_reversing: bool = False
    original_entry_id: Optional[UUID] = None
    reversal_reason_code: Optional[str] = None
    reversal_date: Optional[date] = None
    original_document_number: Optional[str] = None

    created_at: datetime
    lines: list[JournalLine]

    model_config = ConfigDict(from_attributes=True)


# ── APPROVAL / REJECT / REVERSE REQUESTS ─────────────────────────────────────

class JournalApproveRequest(BaseModel):
    reason: Optional[str] = None


class JournalRejectRequest(BaseModel):
    reason: str = Field(..., min_length=5, description="Lý do từ chối bắt buộc")


class JournalReverseRequest(BaseModel):
    reversal_date: date
    reason: str = Field(..., min_length=5, description="Lý do đảo bút toán")


# ── TRIAL BALANCE ─────────────────────────────────────────────────────────────

class TrialBalanceRow(BaseModel):
    code: str
    name: str
    account_type: str
    total_debit: Decimal = Decimal("0")
    total_credit: Decimal = Decimal("0")
    net_balance: Decimal = Decimal("0")


class TrialBalance(BaseModel):
    as_of: date
    currency: str
    rows: list[TrialBalanceRow]
    total_debit: Decimal = Decimal("0")
    total_credit: Decimal = Decimal("0")
    is_balanced: bool = False


class FinancialStatementLine(BaseModel):
    code: Optional[str] = None
    label: str
    account_type: Optional[str] = None
    amount: Decimal = Decimal("0")


class BalanceSheet(BaseModel):
    as_of: date
    currency: str
    assets: list[FinancialStatementLine]
    liabilities: list[FinancialStatementLine]
    equity: list[FinancialStatementLine]
    total_assets: Decimal = Decimal("0")
    total_liabilities: Decimal = Decimal("0")
    total_equity: Decimal = Decimal("0")
    accounting_equation_balanced: bool = False


class IncomeStatement(BaseModel):
    from_date: date
    to_date: date
    currency: str
    revenue: list[FinancialStatementLine]
    expenses: list[FinancialStatementLine]
    total_revenue: Decimal = Decimal("0")
    total_expenses: Decimal = Decimal("0")
    net_income: Decimal = Decimal("0")


class CashFlowStatement(BaseModel):
    from_date: date
    to_date: date
    currency: str
    operating: list[FinancialStatementLine]
    investing: list[FinancialStatementLine]
    financing: list[FinancialStatementLine]
    total_operating: Decimal = Decimal("0")
    total_investing: Decimal = Decimal("0")
    total_financing: Decimal = Decimal("0")
    net_cash_flow: Decimal = Decimal("0")


class VASMappingLine(BaseModel):
    account_code: str
    account_name: str
    account_type: str
    vas_code: str
    vas_label: str
    report_section: str


class VASReportPackage(BaseModel):
    standard: str = "VAS"
    company_code: str = "PSP_VN"
    currency: str
    from_date: date
    to_date: date
    trial_balance: TrialBalance
    balance_sheet: BalanceSheet
    income_statement: IncomeStatement
    cash_flow: CashFlowStatement
    mappings: list[VASMappingLine]
    controls: dict[str, bool | str]


class ReportDrilldownRow(BaseModel):
    journal_entry_id: UUID
    journal_line_id: UUID
    entry_date: date
    reference: str
    description: str
    account_code: str
    account_name: str
    debit: Decimal = Decimal("0")
    credit: Decimal = Decimal("0")
    currency: str
    memo: Optional[str] = None
    source_document_type: Optional[str] = None
    source_document_id: Optional[str] = None
    source_transaction_id: Optional[str] = None
    source_txn_ref: Optional[str] = None
    source_table: Optional[str] = None


class ReportDrilldown(BaseModel):
    report_name: str
    account_code: Optional[str] = None
    from_date: date
    to_date: date
    currency: str
    rows: list[ReportDrilldownRow]


class SubledgerReconciliationRow(BaseModel):
    reference: str
    subledger_amount: Decimal = Decimal("0")
    gl_amount: Decimal = Decimal("0")
    difference: Decimal = Decimal("0")
    status: str


class SubledgerReconciliation(BaseModel):
    report_type: str
    as_of: date
    currency: str
    rows: list[SubledgerReconciliationRow]
    total_subledger: Decimal = Decimal("0")
    total_gl: Decimal = Decimal("0")
    difference: Decimal = Decimal("0")
    is_reconciled: bool = False


# ── ACCOUNT STATEMENT ─────────────────────────────────────────────────────────

class StatementRow(BaseModel):
    entry_date: date
    reference: str
    description: str
    debit: Decimal = Decimal("0")
    credit: Decimal = Decimal("0")
    memo: Optional[str] = None
    running_balance: Decimal = Decimal("0")


class AccountStatement(BaseModel):
    account_id: UUID
    from_date: date
    to_date: date
    rows: list[StatementRow]
    closing_balance: Decimal = Decimal("0")


# ── FISCAL PERIOD ─────────────────────────────────────────────────────────────

class FiscalPeriod(BaseModel):
    id: UUID
    period_name: str
    start_date: date
    end_date: date
    status: str                # OPEN | LOCKED | CLOSED
    locked_by: Optional[str] = None
    locked_at: Optional[datetime] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class FiscalPeriodLockRequest(BaseModel):
    pass  # Không cần body — user identity lấy từ JWT


class FiscalPeriodUnlockRequest(BaseModel):
    reason: str = Field(..., min_length=5)


class FiscalPeriodCloseRequest(BaseModel):
    reason: str = Field(..., min_length=5)
    force: bool = False


class FiscalPeriodCloseCheck(BaseModel):
    key: str
    ok: bool
    detail: str


class FiscalPeriodCloseResult(BaseModel):
    period_name: str
    status: str
    closed_by: str
    checks: list[FiscalPeriodCloseCheck]
    run_id: Optional[UUID] = None


# ── BLACKLIST ─────────────────────────────────────────────────────────────────

class BlacklistEntryCreate(BaseModel):
    entry_type: str = Field(..., description="COUNTERPARTY_ACCOUNT | BANK_CODE | MERCHANT_CODE | COUNTRY | NAME_FUZZY")
    value: str
    list_name: str = Field(..., description="INTERNAL_BLACKLIST | OFAC | UN_SANCTIONS | EU_SANCTIONS | SBV_WATCHLIST")
    reason: str
    severity: str = Field(..., description="LOW | MEDIUM | HIGH | CRITICAL")
    expires_at: Optional[datetime] = None


class BlacklistEntry(BaseModel):
    id: UUID
    entry_type: str
    value: str
    list_name: str
    reason: str
    severity: str
    is_active: bool
    added_by: str
    added_at: datetime
    expires_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# ── AUDIT TRAIL ───────────────────────────────────────────────────────────────

class AuditTrailRow(BaseModel):
    id: str
    entity_type: str
    entity_id: str
    action: str
    performed_by: str
    performed_at: datetime
    field_name: Optional[str] = None
    old_value: Optional[str] = None
    new_value: Optional[str] = None
    reason: Optional[str] = None
    ip_address: Optional[str] = None
