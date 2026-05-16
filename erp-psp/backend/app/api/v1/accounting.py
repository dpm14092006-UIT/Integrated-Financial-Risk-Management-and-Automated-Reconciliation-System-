from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.core.dependencies import get_db
from app.core.rbac import Role, get_current_user, require_role
from app.services.accounting_foundation_service import (
    create_cost_allocation_rule,
    create_fixed_asset,
    create_tax_document,
    list_master_data,
    run_cost_allocation,
    run_fixed_asset_depreciation,
)
from app.services.controlling_service import (
    allocate_by_skf,
    create_cost_element,
    create_skf,
    deactivate_cost_element,
    get_client,
    get_controlling_area,
    get_cost_element,
    get_skf_values,
    list_clients,
    list_company_codes_for_client,
    list_controlling_areas,
    list_cost_elements,
    list_operating_concerns,
    list_skfs,
    post_skf_value,
)

router = APIRouter(prefix="/accounting", tags=["accounting-foundation"])


class FixedAssetCreateRequest(BaseModel):
    asset_code: str = Field(..., min_length=2, max_length=60)
    name: str = Field(..., min_length=2)
    acquisition_date: date
    original_cost: Decimal = Field(..., gt=0)
    useful_life_months: int = Field(..., gt=0)
    currency: str = Field(default="VND", min_length=3, max_length=10)
    company_code: str = "PSP_VN"
    business_area: str = "PAYMENTS"
    cost_center_code: str | None = None


class DepreciationRunRequest(BaseModel):
    period_name: str = Field(..., examples=["2026-05"])


class CostAllocationRuleCreateRequest(BaseModel):
    rule_code: str = Field(..., min_length=2, max_length=60)
    name: str = Field(..., min_length=2)
    sender_cost_center: str
    receiver_cost_center: str
    allocation_basis: str = Field(..., description="PERCENTAGE | HEADCOUNT | AREA | USAGE_MINUTES | MANUAL_AMOUNT")
    allocation_value: Decimal = Field(..., gt=0)
    cost_element_account_code: str = "642"
    secondary_cost_element_code: str = "943"
    cycle_type: str = Field(default="DISTRIBUTION", description="DISTRIBUTION | ASSESSMENT")


class CostAllocationRunRequest(BaseModel):
    rule_code: str
    period_name: str
    base_amount: Decimal = Field(..., gt=0)
    currency: str = Field(default="VND", min_length=3, max_length=10)


class TaxDocumentCreateRequest(BaseModel):
    document_ref: str = Field(..., min_length=2, max_length=80)
    tax_code: str
    taxable_amount: Decimal = Field(..., gt=0)
    source_document_type: str = Field(..., min_length=2)
    source_document_id: str | None = None
    currency: str = Field(default="VND", min_length=3, max_length=10)


@router.get(
    "/master-data/{table_name}",
    response_model=list[dict],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.COMPLIANCE))],
    summary="Xem master data kế toán: company, COA, customer/vendor, cost/profit center, tax, fixed assets",
)
async def read_master_data(
    table_name: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
):
    try:
        return list_master_data(conn, table_name)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/fixed-assets",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO))],
    summary="Tạo fixed asset master để chạy khấu hao",
)
async def create_asset(
    payload: FixedAssetCreateRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    try:
        return create_fixed_asset(conn, **payload.model_dump(), created_by=current_user["sub"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/fixed-assets/depreciation-runs",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
    summary="Chạy khấu hao fixed assets theo kỳ và tự động post G/L",
)
async def run_depreciation(
    payload: DepreciationRunRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    try:
        return run_fixed_asset_depreciation(conn, period_name=payload.period_name, run_by=current_user["sub"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/tax-documents",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO))],
    summary="Tạo tax document và post VAT/CIT vào G/L",
)
async def post_tax_document(
    payload: TaxDocumentCreateRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    try:
        return create_tax_document(conn, **payload.model_dump(), created_by=current_user["sub"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/cost-allocation/rules",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
    summary="Tạo rule phân bổ chi phí giữa cost centers",
)
async def create_allocation_rule(
    payload: CostAllocationRuleCreateRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    try:
        return create_cost_allocation_rule(conn, **payload.model_dump(), created_by=current_user["sub"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/cost-allocation/runs",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
    summary="Chạy cost allocation và tự động post CO allocation journal",
)
async def run_allocation(
    payload: CostAllocationRunRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    try:
        return run_cost_allocation(conn, **payload.model_dump(), run_by=current_user["sub"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get(
    "/cost-allocation/runs",
    response_model=list[dict],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO))],
    summary="Danh sách cost allocation runs",
)
async def list_allocation_runs(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    period_name: str | None = Query(None),
):
    params = []
    where = ""
    if period_name:
        where = "WHERE r.period_name = ?"
        params.append(period_name)
    rows = conn.execute(
        f"""
        SELECT r.id, cr.rule_code, cr.name, cr.sender_cost_center, cr.receiver_cost_center,
               r.period_name, r.allocated_amount, r.currency, r.journal_entry_id,
               r.status, r.run_by, r.run_at
        FROM cost_allocation_runs r
        JOIN cost_allocation_rules cr ON cr.id = r.rule_id
        {where}
        ORDER BY r.run_at DESC
        """,
        params,
    ).fetchall()
    return [
        {
            "id": str(row[0]),
            "rule_code": row[1],
            "name": row[2],
            "sender_cost_center": row[3],
            "receiver_cost_center": row[4],
            "period_name": row[5],
            "allocated_amount": row[6],
            "currency": row[7],
            "journal_entry_id": str(row[8]) if row[8] else None,
            "status": row[9],
            "run_by": row[10],
            "run_at": row[11],
        }
        for row in rows
    ]


# ── CLIENTS (SAP multi-tenancy) ──────────────────────────────────────────────

@router.get(
    "/clients",
    response_model=list[dict],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.COMPLIANCE))],
    summary="Danh sách clients (SAP top of org hierarchy)",
)
async def list_clients_endpoint(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    active_only: bool = Query(True),
):
    return list_clients(conn, active_only=active_only)


@router.get(
    "/clients/{code}",
    response_model=dict,
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.COMPLIANCE))],
    summary="Chi tiết client",
)
async def get_client_endpoint(
    code: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
):
    return get_client(conn, code)


@router.get(
    "/clients/{code}/company-codes",
    response_model=list[dict],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.COMPLIANCE))],
    summary="Danh sách Company Codes thuộc về 1 client",
)
async def list_company_codes_for_client_endpoint(
    code: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    active_only: bool = Query(True),
):
    return list_company_codes_for_client(conn, code, active_only=active_only)


# ── CONTROLLING AREA / OPERATING CONCERN ─────────────────────────────────────

@router.get(
    "/controlling-areas",
    response_model=list[dict],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.COMPLIANCE))],
    summary="Danh sách Controlling Area",
)
async def list_controlling_areas_endpoint(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    operating_concern: str | None = Query(None),
    active_only: bool = Query(True),
):
    return list_controlling_areas(conn, operating_concern=operating_concern, active_only=active_only)


@router.get(
    "/controlling-areas/{code}",
    response_model=dict,
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.COMPLIANCE))],
    summary="Chi tiết Controlling Area",
)
async def get_controlling_area_endpoint(
    code: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
):
    return get_controlling_area(conn, code)


@router.get(
    "/operating-concerns",
    response_model=list[dict],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.COMPLIANCE))],
    summary="Danh sách Operating Concern",
)
async def list_operating_concerns_endpoint(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    active_only: bool = Query(True),
):
    return list_operating_concerns(conn, active_only=active_only)


# ── COST ELEMENTS (Controlling) ───────────────────────────────────────────────

class CostElementCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=20)
    name: str = Field(..., min_length=2)
    cost_element_type: str = Field(..., description="PRIMARY | SECONDARY")
    category: str = Field(..., description="01 | 11 | 42 | 43")
    gl_account_code: str | None = None
    controlling_area: str = "CA_PSP"


@router.get(
    "/cost-elements",
    response_model=list[dict],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.COMPLIANCE))],
    summary="Danh sách cost elements (Primary/Secondary)",
)
async def list_cost_elements_endpoint(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    cost_element_type: str | None = Query(None, description="PRIMARY | SECONDARY"),
    category: str | None = Query(None),
    controlling_area: str | None = Query(None),
    active_only: bool = Query(True),
):
    return list_cost_elements(
        conn,
        cost_element_type=cost_element_type,
        category=category,
        controlling_area=controlling_area,
        active_only=active_only,
    )


@router.get(
    "/cost-elements/{code}",
    response_model=dict,
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.COMPLIANCE))],
    summary="Xem chi tiết cost element",
)
async def get_cost_element_endpoint(
    code: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
):
    return get_cost_element(conn, code)


@router.post(
    "/cost-elements",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
    summary="Tạo cost element mới",
)
async def create_cost_element_endpoint(
    payload: CostElementCreateRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    return create_cost_element(
        conn,
        code=payload.code,
        name=payload.name,
        cost_element_type=payload.cost_element_type,
        category=payload.category,
        gl_account_code=payload.gl_account_code,
        controlling_area=payload.controlling_area,
        created_by=current_user["sub"],
    )


@router.patch(
    "/cost-elements/{code}/deactivate",
    response_model=dict,
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
    summary="Vô hiệu hóa cost element",
)
async def deactivate_cost_element_endpoint(
    code: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
    reason: str = Query(..., min_length=5),
):
    return deactivate_cost_element(
        conn, code,
        deactivated_by=current_user["sub"],
        reason=reason,
    )


# ── STATISTICAL KEY FIGURES ───────────────────────────────────────────────────

class SKFCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=20)
    name: str = Field(..., min_length=2)
    unit_of_measure: str = Field(..., examples=["PERSON", "SQM", "MINUTE"])
    category: str = Field(..., description="FIXED | TOTAL")
    controlling_area: str = "CA_PSP"


class SKFValueRequest(BaseModel):
    skf_code: str
    cost_center_code: str
    period_name: str = Field(..., examples=["2026-05"])
    value: Decimal = Field(..., ge=0)


class SKFAllocationRequest(BaseModel):
    sender_cost_center: str
    receiver_cost_centers: list[str]
    skf_code: str
    period_name: str
    total_amount: Decimal = Field(..., gt=0)
    secondary_cost_element_code: str = "SCE_ALLOC_943"
    cost_element_account_code: str = "943"


@router.get(
    "/skfs",
    response_model=list[dict],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO))],
    summary="Danh sách Statistical Key Figures",
)
async def list_skfs_endpoint(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    category: str | None = Query(None, description="FIXED | TOTAL"),
    active_only: bool = Query(True),
):
    return list_skfs(conn, category=category, active_only=active_only)


@router.post(
    "/skfs",
    response_model=dict,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
    summary="Tạo Statistical Key Figure",
)
async def create_skf_endpoint(
    payload: SKFCreateRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    return create_skf(
        conn, code=payload.code, name=payload.name,
        unit_of_measure=payload.unit_of_measure,
        category=payload.category,
        controlling_area=payload.controlling_area,
        created_by=current_user["sub"],
    )


@router.get(
    "/skf-values",
    response_model=list[dict],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO))],
    summary="Danh sách giá trị SKF",
)
async def list_skf_values_endpoint(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    skf_code: str | None = Query(None),
    cost_center_code: str | None = Query(None),
    period_name: str | None = Query(None),
):
    return get_skf_values(
        conn, skf_code=skf_code,
        cost_center_code=cost_center_code, period_name=period_name,
    )


@router.post(
    "/skf-values",
    response_model=dict,
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO))],
    summary="Đăng giá trị SKF cho cost center / period",
)
async def post_skf_value_endpoint(
    payload: SKFValueRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    return post_skf_value(
        conn,
        skf_code=payload.skf_code,
        cost_center_code=payload.cost_center_code,
        period_name=payload.period_name,
        value=payload.value,
        posted_by=current_user["sub"],
    )


@router.post(
    "/skf-allocations",
    response_model=list[dict],
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
    summary="Phân bổ chi phí theo Statistical Key Figure",
)
async def allocate_by_skf_endpoint(
    payload: SKFAllocationRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
):
    return allocate_by_skf(
        conn,
        sender_cost_center=payload.sender_cost_center,
        receiver_cost_centers=payload.receiver_cost_centers,
        skf_code=payload.skf_code,
        period_name=payload.period_name,
        total_amount=payload.total_amount,
        secondary_cost_element_code=payload.secondary_cost_element_code,
        cost_element_account_code=payload.cost_element_account_code,
        posted_by=current_user["sub"],
    )
