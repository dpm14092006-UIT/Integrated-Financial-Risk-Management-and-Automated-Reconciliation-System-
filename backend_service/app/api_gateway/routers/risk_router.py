from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from ..dependencies import get_db
from ..schemas.risk import RiskScoreOut, STRReportOut, XAIExplanationOut
from ..services import risk_service, str_generator
from ...core.config import Settings
from ...core.rbac import Role, require_role

router = APIRouter(prefix="/v1", tags=["risk"])

_settings = Settings()


# ---------------------------------------------------------------------------
# Risk scoring
# ---------------------------------------------------------------------------

@router.post(
    "/transactions/{transaction_id}/score",
    response_model=RiskScoreOut,
    dependencies=[Depends(require_role(Role.FINANCE, Role.ADMIN))],
)
async def score_transaction(
    transaction_id: str,
    conn=Depends(get_db),
):
    try:
        return await risk_service.score_transaction(
            conn,
            transaction_id=transaction_id,
            bentoml_url=_settings.bentoml_url,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Scoring service error: {exc}",
        )


@router.get(
    "/risk-scores/{score_id}",
    response_model=RiskScoreOut,
    dependencies=[Depends(require_role(Role.FINANCE, Role.CFO))],
)
def get_risk_score(score_id: str, conn=Depends(get_db)):
    try:
        return risk_service.get_risk_score_by_id(conn, score_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.get(
    "/risk-scores",
    response_model=RiskScoreOut,
    dependencies=[Depends(require_role(Role.FINANCE, Role.CFO))],
)
def get_risk_score_by_transaction(transaction_id: str, conn=Depends(get_db)):
    try:
        return risk_service.get_risk_score_by_transaction(conn, transaction_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


# ---------------------------------------------------------------------------
# STR reports
# ---------------------------------------------------------------------------

@router.post(
    "/str-reports/generate/{transaction_id}",
    response_model=STRReportOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.FINANCE, Role.ADMIN))],
)
def generate_str(
    transaction_id: str,
    submitted_by: str,
    conn=Depends(get_db),
):
    try:
        return str_generator.generate_str_report(conn, transaction_id, submitted_by)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))


@router.get(
    "/str-reports/{report_id}",
    response_model=STRReportOut,
    dependencies=[Depends(require_role(Role.FINANCE, Role.CFO))],
)
def get_str_report(report_id: str, conn=Depends(get_db)):
    try:
        return str_generator.get_str_report(conn, report_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.get(
    "/str-reports/{report_id}/export/pdf",
    dependencies=[Depends(require_role(Role.FINANCE, Role.CFO))],
)
def export_str_pdf(report_id: str, conn=Depends(get_db)):
    try:
        pdf_bytes = str_generator.export_str_pdf(conn, report_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    return StreamingResponse(
        iter([pdf_bytes]),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="STR_{report_id}.pdf"',
            "Content-Length": str(len(pdf_bytes)),
        },
    )


@router.get(
    "/str-reports/{report_id}/export/json",
    dependencies=[Depends(require_role(Role.FINANCE, Role.CFO))],
)
def export_str_json(report_id: str, conn=Depends(get_db)):
    try:
        return str_generator.export_str_json(conn, report_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
