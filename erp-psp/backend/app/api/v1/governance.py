from __future__ import annotations

from typing import Annotated, Any

import duckdb
from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.dependencies import get_db
from app.core.rbac import Role, get_current_user, require_role
from app.schemas.governance import (
    DecisionOverrideApprovalRequest,
    DecisionOverrideCreateRequest,
    MasterDataApprovalDecisionRequest,
    MasterDataApprovalRequestCreate,
    ReconciliationToleranceUpdateRequest,
    ReportSignoffRequest,
    RiskPolicyUpdateRequest,
)
from app.services import governance_service

router = APIRouter(prefix="/governance", tags=["governance"])


@router.get(
    "/risk-policy",
    dependencies=[Depends(require_role(Role.CFO, Role.CHIEF_ACCOUNTANT, Role.COMPLIANCE, Role.ADMIN))],
)
async def get_risk_policy(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
) -> dict[str, Any]:
    return governance_service.get_active_risk_policy(conn)


@router.put(
    "/risk-policy",
    dependencies=[Depends(require_role(Role.CFO, Role.ADMIN))],
)
async def update_risk_policy(
    payload: RiskPolicyUpdateRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    try:
        return governance_service.upsert_risk_policy(
            conn,
            updated_by=current_user["sub"],
            **payload.model_dump(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.put(
    "/reconciliation-tolerances",
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
)
async def upsert_reconciliation_tolerance(
    payload: ReconciliationToleranceUpdateRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    try:
        return governance_service.upsert_reconciliation_tolerance(
            conn,
            updated_by=current_user["sub"],
            **payload.model_dump(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/overrides",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.CFO, Role.COMPLIANCE, Role.ADMIN))],
)
async def create_override(
    payload: DecisionOverrideCreateRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    try:
        return governance_service.create_decision_override(
            conn,
            requested_by=current_user["sub"],
            **payload.model_dump(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post(
    "/overrides/{override_id}/approve",
    dependencies=[Depends(require_role(Role.CFO, Role.COMPLIANCE, Role.ADMIN))],
)
async def approve_override(
    override_id: str,
    payload: DecisionOverrideApprovalRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    try:
        return governance_service.approve_decision_override(
            conn,
            override_id,
            approved_by=current_user["sub"],
            approval_reason=payload.approval_reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/report-signoffs",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.COMPLIANCE, Role.ADMIN))],
)
async def sign_report(
    payload: ReportSignoffRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    return governance_service.sign_report(
        conn,
        signed_off_by=current_user["sub"],
        **payload.model_dump(),
    )


@router.get(
    "/master-data-approvals",
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.COMPLIANCE, Role.ADMIN))],
)
async def list_master_data_approvals(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    entity_type: str | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
) -> dict[str, Any]:
    return {
        "items": governance_service.list_master_data_approval_requests(
            conn,
            entity_type=entity_type,
            status=status_filter,
        )
    }


@router.post(
    "/master-data-approvals",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.COMPLIANCE, Role.ADMIN))],
)
async def create_master_data_approval(
    payload: MasterDataApprovalRequestCreate,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    return governance_service.create_master_data_approval_request(
        conn,
        requested_by=current_user["sub"],
        entity_type=payload.entity_type,
        action=payload.action,
        payload=payload.payload,
        reason=payload.reason,
    )


@router.post(
    "/master-data-approvals/{request_id}/approve",
    dependencies=[Depends(require_role(Role.CFO, Role.COMPLIANCE, Role.ADMIN))],
)
async def approve_master_data_approval(
    request_id: str,
    payload: MasterDataApprovalDecisionRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    try:
        return governance_service.approve_master_data_request(
            conn,
            request_id,
            approved_by=current_user["sub"],
            reason=payload.reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/master-data-approvals/{request_id}/reject",
    dependencies=[Depends(require_role(Role.CFO, Role.COMPLIANCE, Role.ADMIN))],
)
async def reject_master_data_approval(
    request_id: str,
    payload: MasterDataApprovalDecisionRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict[str, Any]:
    try:
        return governance_service.reject_master_data_request(
            conn,
            request_id,
            rejected_by=current_user["sub"],
            reason=payload.reason,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post(
    "/sla/escalate",
    dependencies=[Depends(require_role(Role.CHIEF_ACCOUNTANT, Role.CFO, Role.COMPLIANCE, Role.ADMIN))],
)
async def run_sla_escalation(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
) -> dict[str, Any]:
    return governance_service.run_sla_escalation(conn)
