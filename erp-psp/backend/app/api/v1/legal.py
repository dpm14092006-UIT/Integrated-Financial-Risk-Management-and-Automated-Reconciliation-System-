from datetime import date
from typing import Annotated

import duckdb
from fastapi import APIRouter, Depends, Query

from app.core.dependencies import get_db
from app.core.rbac import Role, require_role
from app.services import legal_report_service


router = APIRouter(prefix="/ledger", tags=["legal-reports"])


@router.get("/vouchers/{document_number}")
async def get_voucher(
    document_number: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _: Annotated[dict, Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
) -> dict:
    return legal_report_service.voucher(conn, document_number)


@router.post("/legal-reports/{report_type}/generate")
async def generate_legal_report(
    report_type: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
    period_from: date = Query(...),
    period_to: date = Query(...),
    ledger_code: str = Query("VAS"),
) -> dict:
    return legal_report_service.generate_report(
        conn,
        report_type=report_type,
        period_from=period_from,
        period_to=period_to,
        ledger_code=ledger_code.upper(),
        generated_by=current_user.get("email") or current_user["sub"],
    )


@router.get("/legal-reports/{report_type}")
async def list_legal_report_runs(
    report_type: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _: Annotated[dict, Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
) -> list[dict]:
    return legal_report_service.list_runs(conn, report_type)
