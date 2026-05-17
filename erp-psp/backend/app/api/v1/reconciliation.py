from datetime import date
from pathlib import Path
import time
from typing import Annotated
from uuid import UUID

import duckdb
from fastapi import APIRouter, Depends, File, Query, UploadFile
from starlette.concurrency import run_in_threadpool

from app.core.dependencies import get_db, get_event_publisher
from app.core.event_publisher import EventPublisher
from app.core.events import ReconciliationEvent
from app.core.rbac import Role, require_role
from app.schemas.reconciliation import (
    BankCode,
    IngestResult,
    ReconciliationResult,
    ReconciliationRunRequest,
    ReconciliationSummary,
    ReconciliationStatusSummary,
    ResolveReconciliationRequest,
)
from app.services import reconciliation_service


router = APIRouter(prefix="/reconciliation", tags=["reconciliation"])


@router.post(
    "/import",
    response_model=IngestResult,
    dependencies=[Depends(require_role(Role.FINANCE))],
)
async def import_statement(
    bank_code: BankCode,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    file: UploadFile = File(...),
):
    upload_dir = Path("data") / "statements" / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    # Fix: sanitise filename to prevent path-traversal (e.g. "../../evil")
    safe_filename = Path(file.filename or "upload").name or "upload"
    target_path = upload_dir / f"{bank_code}_{safe_filename}"
    target_path.write_bytes(await file.read())
    return reconciliation_service.ingest_bank_statement(conn, str(target_path), bank_code)


@router.post(
    "/run",
    response_model=ReconciliationSummary,
    dependencies=[Depends(require_role(Role.FINANCE))],
)
async def run_reconciliation(
    payload: ReconciliationRunRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    publisher: Annotated[EventPublisher, Depends(get_event_publisher)],
):
    started_at = time.perf_counter()
    summary = await run_in_threadpool(
        reconciliation_service.run_reconciliation,
        conn,
        payload.from_date,
        payload.to_date,
        payload.bank_code,
    )
    await publisher.publish(
        ReconciliationEvent(
            bank_code=payload.bank_code,
            matched=summary.matched,
            partial=summary.partial,
            unmatched=summary.unmatched,
            run_duration_seconds=round(time.perf_counter() - started_at, 4),
        )
    )
    return summary


@router.get(
    "/summary",
    response_model=ReconciliationStatusSummary,
    dependencies=[Depends(require_role(Role.FINANCE, Role.CFO))],
)
def summarize_results(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    from_date: date | None = Query(default=None),
    to_date: date | None = Query(default=None),
):
    return reconciliation_service.summarize_results(conn, from_date, to_date)


@router.get(
    "/results",
    response_model=list[ReconciliationResult],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CFO))],
)
def list_results(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    status: str | None = Query(default=None),
    from_date: date | None = Query(default=None),
    to_date: date | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=5000),
    offset: int = Query(default=0, ge=0),
):
    return reconciliation_service.list_results(conn, status, from_date, to_date, limit, offset)


@router.patch(
    "/{result_id}/resolve",
    response_model=ReconciliationResult,
)
async def resolve_result(
    result_id: UUID,
    payload: ResolveReconciliationRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    # Fix: derive resolved_by from the authenticated token, not client-supplied body,
    # so that the audit trail cannot be spoofed.
    current_user: Annotated[dict, Depends(require_role(Role.FINANCE))],
):
    resolved_by: str = current_user.get("email") or current_user["sub"]
    return reconciliation_service.resolve_partial(conn, result_id, payload.action, resolved_by)
