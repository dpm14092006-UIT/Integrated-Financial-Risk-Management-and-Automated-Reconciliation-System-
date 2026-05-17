from typing import Annotated

import duckdb
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.dependencies import get_db
from app.core.rbac import Role, require_role
from app.services import credit_service


router = APIRouter(prefix="/credit", tags=["credit-control"])


class CreditDecisionRequest(BaseModel):
    party_id: str
    reason: str


@router.get("/exposure/{party_id}")
async def credit_exposure(
    party_id: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _: Annotated[dict, Depends(require_role(Role.FINANCE, Role.CFO, Role.ADMIN))],
) -> dict:
    return credit_service.exposure(conn, party_id)


@router.post("/block")
async def block_credit(
    payload: CreditDecisionRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(require_role(Role.CFO, Role.ADMIN))],
) -> dict:
    return credit_service.block(
        conn,
        party_id=payload.party_id,
        reviewer=current_user.get("email") or current_user["sub"],
        reason=payload.reason,
    )


@router.post("/release")
async def release_credit(
    payload: CreditDecisionRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(require_role(Role.CFO, Role.ADMIN))],
) -> dict:
    return credit_service.release(
        conn,
        party_id=payload.party_id,
        reviewer=current_user.get("email") or current_user["sub"],
        reason=payload.reason,
    )
