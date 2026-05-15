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
