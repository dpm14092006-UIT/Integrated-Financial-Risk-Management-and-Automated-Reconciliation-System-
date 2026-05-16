"""Immutable field-level audit trail service.

Tất cả thao tác ghi audit là append-only — không update, không delete.
Gọi hàm này SAU KHI thực hiện thao tác thành công.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

import duckdb


def log(
    conn: duckdb.DuckDBPyConnection,
    *,
    entity_type: str,
    entity_id: UUID | str,
    action: str,
    performed_by: str,
    field_name: str | None = None,
    old_value: Any = None,
    new_value: Any = None,
    reason: str | None = None,
    ip_address: str | None = None,
    session_id: str | None = None,
) -> None:
    """Ghi một dòng audit trail. Không bao giờ raise exception — lỗi audit chỉ được log stderr."""
    try:
        conn.execute(
            """
            INSERT INTO audit_trail (
                id, entity_type, entity_id, action,
                performed_by, performed_at,
                field_name, old_value, new_value,
                reason, ip_address, session_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                str(uuid4()),
                entity_type,
                str(entity_id),
                action,
                performed_by,
                datetime.now(timezone.utc),
                field_name,
                _str(old_value),
                _str(new_value),
                reason,
                ip_address,
                session_id,
            ],
        )
    except Exception as exc:  # noqa: BLE001
        import sys
        print(f"[AUDIT] WARN: failed to write audit trail — {exc}", file=sys.stderr)


def log_field_change(
    conn: duckdb.DuckDBPyConnection,
    *,
    entity_type: str,
    entity_id: UUID | str,
    performed_by: str,
    changes: dict[str, tuple[Any, Any]],
    reason: str | None = None,
) -> None:
    """Ghi nhiều field thay đổi cùng lúc. changes = {field_name: (old, new)}."""
    for field_name, (old_value, new_value) in changes.items():
        log(
            conn,
            entity_type=entity_type,
            entity_id=entity_id,
            action="UPDATE",
            performed_by=performed_by,
            field_name=field_name,
            old_value=old_value,
            new_value=new_value,
            reason=reason,
        )


def get_trail(
    conn: duckdb.DuckDBPyConnection,
    entity_type: str,
    entity_id: UUID | str,
    limit: int = 100,
) -> list[dict]:
    rows = conn.execute(
        """
        SELECT
            id, entity_type, entity_id, action,
            performed_by, performed_at,
            field_name, old_value, new_value,
            reason, ip_address
        FROM audit_trail
        WHERE entity_type = ? AND entity_id = ?
        ORDER BY performed_at DESC
        LIMIT ?
        """,
        [entity_type, str(entity_id), limit],
    ).fetchall()
    return [
        {
            "id": str(r[0]) if r[0] is not None else None,
            "entity_type": r[1],
            "entity_id": str(r[2]) if r[2] is not None else None,
            "action": r[3], "performed_by": r[4], "performed_at": r[5],
            "field_name": r[6], "old_value": r[7], "new_value": r[8],
            "reason": r[9], "ip_address": r[10],
        }
        for r in rows
    ]


def search_trail(
    conn: duckdb.DuckDBPyConnection,
    *,
    entity_type: str | None = None,
    entity_id: str | None = None,
    performed_by: str | None = None,
    action: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    limit: int = 200,
) -> list[dict]:
    clauses: list[str] = []
    params: list[Any] = []
    if entity_type:
        clauses.append("entity_type = ?")
        params.append(entity_type)
    if entity_id:
        clauses.append("entity_id = ?")
        params.append(entity_id)
    if performed_by:
        clauses.append("performed_by = ?")
        params.append(performed_by)
    if action:
        clauses.append("action = ?")
        params.append(action.upper())
    if from_date:
        clauses.append("performed_at >= CAST(? AS TIMESTAMPTZ)")
        params.append(from_date)
    if to_date:
        clauses.append("performed_at <= CAST(? AS TIMESTAMPTZ)")
        params.append(to_date)

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""
        SELECT
            id, entity_type, entity_id, action,
            performed_by, performed_at,
            field_name, old_value, new_value,
            reason, ip_address
        FROM audit_trail
        {where}
        ORDER BY performed_at DESC
        LIMIT ?
        """,
        [*params, limit],
    ).fetchall()
    return [
        {
            "id": str(r[0]) if r[0] is not None else None,
            "entity_type": r[1],
            "entity_id": str(r[2]) if r[2] is not None else None,
            "action": r[3], "performed_by": r[4], "performed_at": r[5],
            "field_name": r[6], "old_value": r[7], "new_value": r[8],
            "reason": r[9], "ip_address": r[10],
        }
        for r in rows
    ]


def _str(value: Any) -> str | None:
    if value is None:
        return None
    return str(value)
