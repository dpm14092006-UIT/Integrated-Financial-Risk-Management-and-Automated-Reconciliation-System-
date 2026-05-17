from datetime import date
from typing import Annotated
from uuid import UUID

import duckdb
from fastapi import APIRouter, Depends, Query

from app.core.dependencies import get_db
from app.core.rbac import Role, require_role
from app.schemas.finance import AgingReport, Invoice, InvoiceCreate, MarkInvoicePaidRequest, ReceiptRequest
from app.services import ar_service


router = APIRouter(tags=["accounts-receivable"])


@router.post(
    "/invoices",
    response_model=Invoice,
)
async def create_invoice(
    invoice: InvoiceCreate,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _: Annotated[dict, Depends(require_role(Role.FINANCE, Role.ADMIN))],
):
    return ar_service.create_invoice(conn, invoice)


@router.get(
    "/invoices",
    response_model=list[Invoice],
)
async def list_invoices(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _: Annotated[dict, Depends(require_role(Role.FINANCE, Role.CFO))],
    offset: int = Query(default=0, ge=0, description="Number of records to skip"),
    limit: int = Query(default=100, ge=1, le=500, description="Maximum records to return"),
):
    return ar_service.list_invoices(conn, offset=offset, limit=limit)


@router.get(
    "/invoices/{invoice_id}",
    response_model=Invoice,
)
async def get_invoice(
    invoice_id: UUID,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _: Annotated[dict, Depends(require_role(Role.FINANCE, Role.CFO))],
):
    return ar_service.get_invoice(conn, invoice_id)


@router.patch(
    "/invoices/{invoice_id}/mark-paid",
    response_model=Invoice,
)
async def mark_invoice_paid(
    invoice_id: UUID,
    payload: MarkInvoicePaidRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    # Fix: extract the acting user from the verified JWT instead of trusting the
    # client-supplied paid_by field for audit-trail integrity.
    current_user: Annotated[dict, Depends(require_role(Role.FINANCE, Role.ADMIN))],
):
    paid_by: str = current_user.get("email") or current_user["sub"]
    return ar_service.mark_paid(conn, invoice_id, payload.payment_ref, paid_by)


@router.post(
    "/ar/invoices/{invoice_id}/receipts",
    response_model=Invoice,
)
async def receive_invoice_open_item(
    invoice_id: UUID,
    payload: ReceiptRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(require_role(Role.FINANCE, Role.ADMIN))],
):
    paid_by: str = current_user.get("email") or current_user["sub"]
    return ar_service.mark_paid(
        conn,
        invoice_id,
        payload.payment_ref,
        paid_by,
        amount=payload.amount,
        clearing_type=payload.clearing_type,
    )


@router.get(
    "/reports/aging",
    response_model=AgingReport,
)
async def get_aging_report(
    as_of: date,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _: Annotated[dict, Depends(require_role(Role.FINANCE, Role.CFO))],
):
    return ar_service.get_aging_report(conn, as_of)
