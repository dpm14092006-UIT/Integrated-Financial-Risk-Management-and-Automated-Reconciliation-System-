from datetime import date
from typing import Annotated, Any

import duckdb
from fastapi import APIRouter, Depends, Query

from app.api.v1 import accounting, ap, ar, auth, compliance, credit, governance, ibm, legal, ml, pre_screening, reconciliation, sse, subledger, transactions
from app.api.v1.ledger import router as ledger_router
from app.core.circuit_breaker import ai_engine_breaker
from app.core.dependencies import get_db
from app.core.rbac import Role, require_role

router = APIRouter()

router.include_router(auth.router)
router.include_router(ar.router)
router.include_router(ap.router)
router.include_router(accounting.router)
router.include_router(ledger_router)
router.include_router(subledger.router)
router.include_router(credit.router)
router.include_router(legal.router)
router.include_router(reconciliation.router)
router.include_router(ibm.router)
router.include_router(ml.router)
router.include_router(pre_screening.router)
router.include_router(transactions.router)
router.include_router(sse.router)
router.include_router(compliance.router)
router.include_router(governance.router)


@router.get("/status", tags=["system"])
async def api_status() -> dict[str, str]:
    return {"status": "ok", "version": "v1"}


@router.get("/circuit-breaker/status", tags=["system"])
async def circuit_breaker_status() -> dict[str, Any]:
    return ai_engine_breaker.status()


# ── Management Reports ───────────────────────────────────────────────────────


@router.get(
    "/reports/profit-center-pnl",
    tags=["reports"],
    dependencies=[Depends(require_role(Role.CFO, Role.FINANCE, Role.CHIEF_ACCOUNTANT))],
)
async def report_profit_center_pnl(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    from_date: date = Query(...),
    to_date: date = Query(...),
    currency: str = Query("VND"),
) -> dict[str, Any]:
    from app.services.reporting_service import profit_center_pnl
    return profit_center_pnl(conn, from_date, to_date, currency)


@router.get(
    "/reports/cost-center-summary",
    tags=["reports"],
    dependencies=[Depends(require_role(Role.CFO, Role.FINANCE, Role.CHIEF_ACCOUNTANT))],
)
async def report_cost_center_summary(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    from_date: date = Query(...),
    to_date: date = Query(...),
    currency: str = Query("VND"),
) -> dict[str, Any]:
    from app.services.reporting_service import cost_center_summary
    return cost_center_summary(conn, from_date, to_date, currency)


@router.get(
    "/reports/dashboard",
    tags=["reports"],
    dependencies=[Depends(require_role(Role.CFO, Role.FINANCE, Role.CHIEF_ACCOUNTANT))],
)
async def report_dashboard(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    as_of: date = Query(...),
) -> dict[str, Any]:
    from app.services.reporting_service import management_dashboard
    return management_dashboard(conn, as_of)


@router.post(
    "/fiscal-periods/{period_name}/close-procedures",
    tags=["ledger"],
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO))],
)
async def run_close_procedures(
    period_name: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO))],
) -> dict[str, Any]:
    from app.services.ledger_service import run_period_closing_procedures
    return run_period_closing_procedures(conn, period_name, closed_by=current_user["sub"])
