from datetime import date
from decimal import Decimal
from typing import Annotated
from uuid import UUID

import duckdb
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from app.core.dependencies import get_db
from app.core.rbac import Role, require_role
from app.services import subledger_service


router = APIRouter(prefix="/subledger", tags=["subledger"])


class ClearRequest(BaseModel):
    open_item_id: UUID
    amount: Decimal
    clearing_type: str = "FULL"
    currency: str = "VND"
    payment_document_number: str | None = None


@router.post("/clear")
async def clear_open_item(
    payload: ClearRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
) -> dict:
    actor = current_user.get("email") or current_user["sub"]
    return subledger_service.clear_open_item(
        conn,
        open_item_id=payload.open_item_id,
        amount=payload.amount,
        clearing_type=payload.clearing_type,
        currency=payload.currency,
        created_by=actor,
        payment_document_number=payload.payment_document_number,
    )


@router.get("/open-items")
async def list_open_items(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _: Annotated[dict, Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
    party_type: str | None = Query(None),
    party_id: str | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> list[dict]:
    return subledger_service.list_open_items(
        conn,
        party_type=party_type,
        party_id=party_id,
        status_filter=status_filter,
        limit=limit,
        offset=offset,
    )


@router.get("/aging")
async def aging_report(
    as_of: date,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _: Annotated[dict, Depends(require_role(Role.FINANCE, Role.CHIEF_ACCOUNTANT, Role.CFO, Role.ADMIN))],
    party_type: str | None = Query(None),
) -> dict:
    return subledger_service.aging(conn, as_of=as_of, party_type=party_type)
