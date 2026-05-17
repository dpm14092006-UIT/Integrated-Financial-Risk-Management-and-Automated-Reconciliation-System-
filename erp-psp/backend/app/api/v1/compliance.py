"""Compliance (STR) and Tax API endpoints."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Any

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.core.dependencies import get_db
from app.core.rbac import Role, get_current_user, require_role

router = APIRouter(tags=["compliance"])


# ── STR Endpoints ────────────────────────────────────────────────────────────


class STRCreateRequest(BaseModel):
    transaction_id: str
    risk_score_id: str
    payload: dict[str, Any] | None = None


class STRActionRequest(BaseModel):
    reason: str | None = None


@router.post(
    "/str-reports",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.COMPLIANCE, Role.ADMIN))],
)
async def create_str(
    body: STRCreateRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    from app.services.str_service import create_str_draft

    try:
        return create_str_draft(
            conn,
            transaction_id=body.transaction_id,
            risk_score_id=body.risk_score_id,
            submitted_by=current_user["sub"],
            payload=body.payload,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/str-reports/{str_id}/submit-review",
    dependencies=[Depends(require_role(Role.COMPLIANCE, Role.ADMIN))],
)
async def submit_str_for_review(
    str_id: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, str]:
    from app.services.str_service import submit_for_review

    try:
        return submit_for_review(conn, str_id, reviewed_by=current_user["sub"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/str-reports/{str_id}/approve",
    dependencies=[Depends(require_role(Role.COMPLIANCE, Role.ADMIN))],
)
async def approve_str_report(
    str_id: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, str]:
    from app.services.str_service import approve_str

    try:
        return approve_str(conn, str_id, approved_by=current_user["sub"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/str-reports/{str_id}/submit",
    dependencies=[Depends(require_role(Role.COMPLIANCE, Role.ADMIN))],
)
async def submit_str_to_sbv(
    str_id: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, str]:
    from app.services.str_service import mark_submitted

    try:
        return mark_submitted(conn, str_id, submitted_by=current_user["sub"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/str-reports/{str_id}/acknowledge",
    dependencies=[Depends(require_role(Role.COMPLIANCE, Role.ADMIN))],
)
async def acknowledge_str_report(
    str_id: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, str]:
    from app.services.str_service import acknowledge_str

    try:
        return acknowledge_str(conn, str_id, acknowledged_by=current_user["sub"])
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/str-reports/{str_id}/reject",
    dependencies=[Depends(require_role(Role.COMPLIANCE, Role.ADMIN))],
)
async def reject_str_report(
    str_id: str,
    body: STRActionRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, str]:
    from app.services.str_service import reject_str

    try:
        return reject_str(conn, str_id, rejected_by=current_user["sub"], reason=body.reason or "No reason provided")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/str-reports",
    dependencies=[Depends(require_role(Role.COMPLIANCE, Role.CFO, Role.FINANCE, Role.ADMIN))],
)
async def list_str(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    from app.services.str_service import list_str_reports

    return list_str_reports(conn, status_filter=status_filter, limit=limit, offset=offset)


# ── Tax Endpoints ────────────────────────────────────────────────────────────


class TaxDocumentCreateRequest(BaseModel):
    document_ref: str = Field(min_length=1)
    source_document_type: str
    source_document_id: str
    tax_code: str
    taxable_amount: Decimal = Field(ge=0)
    currency: str = "VND"


@router.post(
    "/tax-documents",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT))],
)
async def create_tax_doc(
    body: TaxDocumentCreateRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    from app.services.tax_service import create_tax_document

    try:
        return create_tax_document(
            conn,
            document_ref=body.document_ref,
            source_document_type=body.source_document_type,
            source_document_id=body.source_document_id,
            tax_code=body.tax_code,
            taxable_amount=body.taxable_amount,
            currency=body.currency,
            created_by=current_user["sub"],
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get(
    "/tax-documents",
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO))],
)
async def list_tax_docs(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    status_filter: str | None = Query(None, alias="status"),
    tax_type: str | None = Query(None),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> dict[str, Any]:
    from app.services.tax_service import list_tax_documents

    return list_tax_documents(conn, status_filter=status_filter, tax_type=tax_type, limit=limit, offset=offset)


@router.get(
    "/tax/vat-summary",
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO))],
)
async def vat_summary(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    from_date: date = Query(...),
    to_date: date = Query(...),
    currency: str = Query("VND"),
) -> dict[str, Any]:
    from app.services.tax_service import get_vat_summary

    return get_vat_summary(conn, from_date, to_date, currency)


@router.get(
    "/tax/calculate",
    dependencies=[Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT))],
)
async def calc_tax(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    tax_code: str = Query(...),
    taxable_amount: Decimal = Query(..., ge=0),
) -> dict[str, Any]:
    from app.services.tax_service import calculate_tax

    try:
        return calculate_tax(conn, tax_code, taxable_amount)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
