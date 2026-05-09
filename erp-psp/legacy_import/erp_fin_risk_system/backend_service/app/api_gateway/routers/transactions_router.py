from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from ..dependencies import get_db
from ..schemas.dashboard import DashboardSummary
from ..schemas.filters import TransactionFilters
from ..schemas.reviews import ReviewCreate, ReviewRead
from ..schemas.transactions import (
    ScoreRequest,
    TransactionCreate,
    TransactionListResponse,
    TransactionRead,
)
from ..services.dashboard_service import DashboardService
from ..services.export_service import ExportService
from ..services.review_service import ReviewService
from ..services.scoring_service import ScoringService
from ..services.transaction_service import TransactionService


router = APIRouter(tags=["transactions"])

_scoring_service = ScoringService()
_transaction_service = TransactionService(_scoring_service)
_review_service = ReviewService()
_dashboard_service = DashboardService()
_export_service = ExportService(_transaction_service)


@router.post("/transactions", response_model=TransactionRead)
def create_transaction(payload: TransactionCreate, conn=Depends(get_db)):
    return _transaction_service.create(conn, payload)


@router.get("/transactions", response_model=TransactionListResponse)
def list_transactions(
    status: Optional[str] = Query(None),
    risk_level: Optional[str] = Query(None),
    include_deleted: bool = Query(False),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    q: Optional[str] = Query(None),
    conn=Depends(get_db),
):
    filters = TransactionFilters(
        status=status,
        risk_level=risk_level,
        include_deleted=include_deleted,
        limit=limit,
        offset=offset,
        query=q,
    )
    return _transaction_service.list(conn, filters)


@router.get("/transactions/{tx_id}", response_model=TransactionRead)
def get_transaction(tx_id: str, conn=Depends(get_db)):
    item = _transaction_service.get(conn, tx_id)
    if not item:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return item


@router.delete("/transactions/{tx_id}")
def delete_transaction(tx_id: str, conn=Depends(get_db)):
    deleted = _transaction_service.soft_delete(conn, tx_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return {"status": "deleted"}


@router.post("/transactions/{tx_id}/score", response_model=TransactionRead)
def rescore_transaction(
    tx_id: str, payload: Optional[ScoreRequest] = None, conn=Depends(get_db)
):
    oracle_override = payload.is_laundering_oracle if payload else None
    item = _transaction_service.rescore(conn, tx_id, oracle_override)
    if not item:
        raise HTTPException(status_code=404, detail="Transaction not found")
    return item


@router.post("/transactions/{tx_id}/review", response_model=ReviewRead)
def review_transaction(tx_id: str, payload: ReviewCreate, conn=Depends(get_db)):
    if not _transaction_service.get(conn, tx_id):
        raise HTTPException(status_code=404, detail="Transaction not found")
    return _review_service.apply_review(conn, tx_id, payload)


@router.get("/dashboard/summary", response_model=DashboardSummary)
def dashboard_summary(conn=Depends(get_db)):
    return _dashboard_service.summary(conn)


@router.get("/export.csv")
def export_csv(
    status: Optional[str] = Query(None),
    risk_level: Optional[str] = Query(None),
    include_deleted: bool = Query(False),
    q: Optional[str] = Query(None),
    conn=Depends(get_db),
):
    filters = TransactionFilters(
        status=status,
        risk_level=risk_level,
        include_deleted=include_deleted,
        limit=10_000,
        offset=0,
        query=q,
    )
    csv_data = _export_service.export_csv(conn, filters)
    filename = f"aml_export_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}.csv"
    headers = {"Content-Disposition": f"attachment; filename={filename}"}
    return StreamingResponse(iter([csv_data]), media_type="text/csv", headers=headers)
