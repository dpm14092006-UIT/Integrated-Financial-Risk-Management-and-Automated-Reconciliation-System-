from typing import Annotated
from uuid import UUID

import duckdb
from fastapi import APIRouter, Depends, Query

from app.core.dependencies import get_db
from app.core.rbac import Role, require_role
from app.schemas.finance import ApproveBillRequest, Bill, BillCreate, BillPaymentRequest, MarkBillPaidRequest, PaymentForecast
from app.services import ap_service


router = APIRouter(tags=["accounts-payable"])


@router.post(
    "/bills",
    response_model=Bill,
)
async def create_bill(
    bill: BillCreate,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(require_role(Role.FINANCE, Role.ADMIN))],
):
    created_by: str = current_user.get("email") or current_user["sub"]
    return ap_service.create_bill(conn, bill, created_by=created_by)


@router.get(
    "/bills",
    response_model=list[Bill],
)
async def list_bills(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _: Annotated[dict, Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO))],
    offset: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=100, ge=1, le=500, description="Maximum records to return"),
):
    return ap_service.list_bills(conn, offset=offset, limit=limit)


@router.patch(
    "/bills/{bill_id}/approve",
    response_model=Bill,
)
async def approve_bill(
    bill_id: UUID,
    payload: ApproveBillRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    # Fix: extract approver from the JWT instead of the client-supplied body.
    current_user: Annotated[dict, Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
):
    approver_id: str = current_user.get("email") or current_user["sub"]
    return ap_service.approve_bill(conn, bill_id, approver_id, approver_role=current_user.get("role"))


@router.patch(
    "/bills/{bill_id}/mark-paid",
    response_model=Bill,
)
async def mark_bill_paid(
    bill_id: UUID,
    payload: MarkBillPaidRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    # Fix: extract paid_by from the JWT instead of the client-supplied body.
    current_user: Annotated[dict, Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
):
    paid_by: str = current_user.get("email") or current_user["sub"]
    return ap_service.mark_bill_paid(conn, bill_id, paid_by, payer_role=current_user.get("role"))


@router.post(
    "/ap/bills/{bill_id}/payments",
    response_model=Bill,
)
async def pay_bill_open_item(
    bill_id: UUID,
    payload: BillPaymentRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
):
    paid_by: str = current_user.get("email") or current_user["sub"]
    return ap_service.mark_bill_paid(
        conn,
        bill_id,
        paid_by,
        payer_role=current_user.get("role"),
        amount=payload.amount,
        clearing_type=payload.clearing_type,
    )


@router.get(
    "/reports/payment-forecast",
    response_model=PaymentForecast,
)
async def get_payment_forecast(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _: Annotated[dict, Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO))],
    days: int = Query(default=30, ge=1, le=365),
):
    return ap_service.get_payment_forecast(conn, days)
