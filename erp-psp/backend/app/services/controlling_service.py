"""Controlling (CO) service — Cost Elements, Statistical Key Figures, Allocation.

Module này phụ trách:
- Cost Element master data (Primary linked to GL, Secondary CO-only)
- Statistical Key Figures (headcount, area, transaction volume…)
- Helpers cho cost allocation (Distribution vs Assessment)
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Optional

import duckdb
from fastapi import HTTPException, status

from app.services import audit_service


# ── CLIENT (SAP multi-tenancy top of hierarchy) ───────────────────────────────

def list_clients(conn: duckdb.DuckDBPyConnection, *, active_only: bool = True) -> list[dict]:
    where = "WHERE is_active = TRUE" if active_only else ""
    rows = conn.execute(
        f"""
        SELECT code, name, country, is_production, is_active, created_at
        FROM clients {where}
        ORDER BY code
        """
    ).fetchall()
    return [
        {
            "code": r[0], "name": r[1], "country": r[2],
            "is_production": r[3], "is_active": r[4], "created_at": r[5],
        }
        for r in rows
    ]


def get_client(conn: duckdb.DuckDBPyConnection, code: str) -> dict:
    row = conn.execute(
        """
        SELECT code, name, country, is_production, is_active, created_at
        FROM clients WHERE code = ?
        """,
        [code],
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"Client {code} không tồn tại")
    return {
        "code": row[0], "name": row[1], "country": row[2],
        "is_production": row[3], "is_active": row[4], "created_at": row[5],
    }


def list_company_codes_for_client(
    conn: duckdb.DuckDBPyConnection,
    client_code: str,
    *,
    active_only: bool = True,
) -> list[dict]:
    where = "WHERE client_code = ?"
    params: list[Any] = [client_code]
    if active_only:
        where += " AND is_active = TRUE"
    rows = conn.execute(
        f"""
        SELECT code, name, country, currency, controlling_area, fiscal_year_variant, is_active
        FROM company_codes {where}
        ORDER BY code
        """,
        params,
    ).fetchall()
    return [
        {
            "code": r[0], "name": r[1], "country": r[2], "currency": r[3],
            "controlling_area": r[4], "fiscal_year_variant": r[5], "is_active": r[6],
        }
        for r in rows
    ]


# ── CONTROLLING AREA / OPERATING CONCERN ──────────────────────────────────────

def list_operating_concerns(conn: duckdb.DuckDBPyConnection, *, active_only: bool = True) -> list[dict]:
    where = "WHERE is_active = TRUE" if active_only else ""
    rows = conn.execute(
        f"SELECT code, name, currency, is_active, created_at FROM operating_concerns {where} ORDER BY code"
    ).fetchall()
    return [
        {"code": r[0], "name": r[1], "currency": r[2], "is_active": r[3], "created_at": r[4]}
        for r in rows
    ]


def list_controlling_areas(
    conn: duckdb.DuckDBPyConnection,
    *,
    operating_concern: Optional[str] = None,
    active_only: bool = True,
) -> list[dict]:
    clauses: list[str] = []
    params: list[Any] = []
    if operating_concern:
        clauses.append("operating_concern = ?")
        params.append(operating_concern)
    if active_only:
        clauses.append("is_active = TRUE")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""
        SELECT code, name, currency, fiscal_year_variant, chart_of_accounts,
               operating_concern, is_active, created_at
        FROM controlling_areas {where}
        ORDER BY code
        """,
        params,
    ).fetchall()
    return [
        {
            "code": r[0], "name": r[1], "currency": r[2],
            "fiscal_year_variant": r[3], "chart_of_accounts": r[4],
            "operating_concern": r[5], "is_active": r[6], "created_at": r[7],
        }
        for r in rows
    ]


def get_controlling_area(conn: duckdb.DuckDBPyConnection, code: str) -> dict:
    row = conn.execute(
        """
        SELECT code, name, currency, fiscal_year_variant, chart_of_accounts,
               operating_concern, is_active, created_at
        FROM controlling_areas WHERE code = ?
        """,
        [code],
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"Controlling area {code} không tồn tại")
    return {
        "code": row[0], "name": row[1], "currency": row[2],
        "fiscal_year_variant": row[3], "chart_of_accounts": row[4],
        "operating_concern": row[5], "is_active": row[6], "created_at": row[7],
    }


# ── COST ELEMENTS ─────────────────────────────────────────────────────────────

def list_cost_elements(
    conn: duckdb.DuckDBPyConnection,
    *,
    cost_element_type: Optional[str] = None,
    category: Optional[str] = None,
    controlling_area: Optional[str] = None,
    active_only: bool = True,
) -> list[dict]:
    clauses: list[str] = []
    params: list[Any] = []
    if cost_element_type:
        clauses.append("cost_element_type = ?")
        params.append(cost_element_type.upper())
    if category:
        clauses.append("category = ?")
        params.append(category)
    if controlling_area:
        clauses.append("controlling_area = ?")
        params.append(controlling_area)
    if active_only:
        clauses.append("is_active = TRUE")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""
        SELECT code, name, cost_element_type, category, gl_account_code,
               controlling_area, is_active, created_at
        FROM cost_elements
        {where}
        ORDER BY cost_element_type, code
        """,
        params,
    ).fetchall()
    return [
        {
            "code": r[0], "name": r[1], "cost_element_type": r[2],
            "category": r[3], "gl_account_code": r[4],
            "controlling_area": r[5], "is_active": r[6], "created_at": r[7],
        }
        for r in rows
    ]


def get_cost_element(conn: duckdb.DuckDBPyConnection, code: str) -> dict:
    row = conn.execute(
        """
        SELECT code, name, cost_element_type, category, gl_account_code,
               controlling_area, is_active, created_at
        FROM cost_elements WHERE code = ?
        """,
        [code],
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Cost element {code} không tồn tại",
        )
    return {
        "code": row[0], "name": row[1], "cost_element_type": row[2],
        "category": row[3], "gl_account_code": row[4],
        "controlling_area": row[5], "is_active": row[6], "created_at": row[7],
    }


def create_cost_element(
    conn: duckdb.DuckDBPyConnection,
    *,
    code: str,
    name: str,
    cost_element_type: str,
    category: str,
    gl_account_code: Optional[str] = None,
    controlling_area: str = "CA_PSP",
    created_by: str,
) -> dict:
    """Create a new cost element.

    Rules:
    - PRIMARY cost element MUST have gl_account_code, and that GL account
      must exist and be EXPENSE or REVENUE.
    - SECONDARY cost element MUST NOT have gl_account_code.
    - Category must match type: 01 (primary cost) / 11 (revenue) → PRIMARY;
      42 (assessment) / 43 (distribution) → SECONDARY.
    """
    cost_element_type = cost_element_type.upper()
    if cost_element_type not in ("PRIMARY", "SECONDARY"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="cost_element_type phải là PRIMARY hoặc SECONDARY",
        )
    if cost_element_type == "PRIMARY":
        if not gl_account_code:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="PRIMARY cost element phải có gl_account_code",
            )
        gl_row = conn.execute(
            "SELECT account_type FROM accounts WHERE code = ? AND is_active = TRUE",
            [gl_account_code],
        ).fetchone()
        if gl_row is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"GL account {gl_account_code} không tồn tại",
            )
        if gl_row[0] not in ("EXPENSE", "REVENUE"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"PRIMARY CE chỉ link với account EXPENSE/REVENUE, không phải {gl_row[0]}",
            )
        if category not in ("01", "11"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="PRIMARY category phải là 01 (cost) hoặc 11 (revenue)",
            )
    else:  # SECONDARY
        if gl_account_code:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="SECONDARY cost element không được có gl_account_code",
            )
        if category not in ("42", "43"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="SECONDARY category phải là 42 (assessment) hoặc 43 (distribution)",
            )

    existing = conn.execute(
        "SELECT 1 FROM cost_elements WHERE code = ?", [code]
    ).fetchone()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cost element {code} đã tồn tại",
        )

    conn.execute(
        """
        INSERT INTO cost_elements (
            code, name, cost_element_type, category, gl_account_code,
            controlling_area, is_active, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, TRUE, ?)
        """,
        [code, name, cost_element_type, category, gl_account_code,
         controlling_area, datetime.now(timezone.utc)],
    )
    audit_service.log(
        conn, entity_type="cost_element", entity_id=code,
        action="CREATE", performed_by=created_by,
        new_value=f"{cost_element_type}:{category}",
        reason=f"Created CE {code}",
    )
    return get_cost_element(conn, code)


def deactivate_cost_element(
    conn: duckdb.DuckDBPyConnection,
    code: str,
    *,
    deactivated_by: str,
    reason: str,
) -> dict:
    """Deactivate a cost element. Cannot deactivate if used by active allocation rules."""
    rows = conn.execute(
        """
        SELECT COUNT(*) FROM cost_allocation_rules
        WHERE is_active = TRUE AND
              (cost_element_account_code = ? OR secondary_cost_element_code = ?)
        """,
        [code, code],
    ).fetchone()
    if rows and rows[0] > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cost element {code} đang được dùng bởi {rows[0]} allocation rule(s)",
        )
    conn.execute(
        "UPDATE cost_elements SET is_active = FALSE WHERE code = ?", [code]
    )
    audit_service.log(
        conn, entity_type="cost_element", entity_id=code,
        action="DEACTIVATE", performed_by=deactivated_by, reason=reason,
    )
    return get_cost_element(conn, code)


# ── STATISTICAL KEY FIGURES ───────────────────────────────────────────────────

def list_skfs(
    conn: duckdb.DuckDBPyConnection,
    *,
    category: Optional[str] = None,
    active_only: bool = True,
) -> list[dict]:
    clauses: list[str] = []
    params: list[Any] = []
    if category:
        clauses.append("category = ?")
        params.append(category.upper())
    if active_only:
        clauses.append("is_active = TRUE")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""
        SELECT code, name, unit_of_measure, category, controlling_area,
               is_active, created_at
        FROM statistical_key_figures
        {where}
        ORDER BY code
        """,
        params,
    ).fetchall()
    return [
        {
            "code": r[0], "name": r[1], "unit_of_measure": r[2],
            "category": r[3], "controlling_area": r[4],
            "is_active": r[5], "created_at": r[6],
        }
        for r in rows
    ]


def create_skf(
    conn: duckdb.DuckDBPyConnection,
    *,
    code: str,
    name: str,
    unit_of_measure: str,
    category: str,
    controlling_area: str = "CA_PSP",
    created_by: str,
) -> dict:
    category = category.upper()
    if category not in ("FIXED", "TOTAL"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="SKF category phải là FIXED hoặc TOTAL",
        )
    existing = conn.execute(
        "SELECT 1 FROM statistical_key_figures WHERE code = ?", [code]
    ).fetchone()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"SKF {code} đã tồn tại",
        )
    conn.execute(
        """
        INSERT INTO statistical_key_figures (code, name, unit_of_measure, category, controlling_area, is_active, created_at)
        VALUES (?, ?, ?, ?, ?, TRUE, ?)
        """,
        [code, name, unit_of_measure, category, controlling_area, datetime.now(timezone.utc)],
    )
    audit_service.log(
        conn, entity_type="skf", entity_id=code,
        action="CREATE", performed_by=created_by,
        new_value=f"{unit_of_measure}:{category}",
    )
    return {
        "code": code, "name": name, "unit_of_measure": unit_of_measure,
        "category": category, "controlling_area": controlling_area,
        "is_active": True,
    }


def post_skf_value(
    conn: duckdb.DuckDBPyConnection,
    *,
    skf_code: str,
    cost_center_code: str,
    period_name: str,
    value: Decimal,
    posted_by: str,
) -> dict:
    """Đăng ký giá trị SKF cho 1 cost center trong 1 period."""
    # Validate SKF exists and active
    skf = conn.execute(
        "SELECT category, is_active FROM statistical_key_figures WHERE code = ?",
        [skf_code],
    ).fetchone()
    if not skf:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"SKF {skf_code} không tồn tại",
        )
    if not skf[1]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"SKF {skf_code} đã bị vô hiệu",
        )

    # Validate cost center exists
    cc = conn.execute(
        "SELECT 1 FROM cost_centers WHERE code = ? AND is_active = TRUE",
        [cost_center_code],
    ).fetchone()
    if not cc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Cost center {cost_center_code} không tồn tại hoặc không active",
        )

    if value < 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="SKF value phải >= 0",
        )

    # Check duplicate via the UNIQUE constraint; we choose upsert semantics:
    # nếu đã có, update value (idempotent posting cho cùng period).
    existing = conn.execute(
        "SELECT id FROM skf_values WHERE skf_code = ? AND cost_center_code = ? AND period_name = ?",
        [skf_code, cost_center_code, period_name],
    ).fetchone()
    if existing:
        conn.execute(
            "UPDATE skf_values SET value = ?, posted_by = ?, posted_at = ? WHERE id = ?",
            [float(value), posted_by, datetime.now(timezone.utc), existing[0]],
        )
        skf_value_id = str(existing[0])
    else:
        from uuid import uuid4
        skf_value_id = str(uuid4())
        conn.execute(
            """
            INSERT INTO skf_values (id, skf_code, cost_center_code, period_name, value, posted_by, posted_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [skf_value_id, skf_code, cost_center_code, period_name,
             float(value), posted_by, datetime.now(timezone.utc)],
        )

    audit_service.log(
        conn, entity_type="skf_value", entity_id=skf_value_id,
        action="UPDATE" if existing else "CREATE",
        performed_by=posted_by,
        new_value=f"{skf_code}@{cost_center_code}/{period_name}={value}",
    )
    return {
        "id": skf_value_id, "skf_code": skf_code,
        "cost_center_code": cost_center_code, "period_name": period_name,
        "value": value, "posted_by": posted_by,
    }


def get_skf_values(
    conn: duckdb.DuckDBPyConnection,
    *,
    skf_code: Optional[str] = None,
    cost_center_code: Optional[str] = None,
    period_name: Optional[str] = None,
) -> list[dict]:
    clauses: list[str] = []
    params: list[Any] = []
    if skf_code:
        clauses.append("skf_code = ?")
        params.append(skf_code)
    if cost_center_code:
        clauses.append("cost_center_code = ?")
        params.append(cost_center_code)
    if period_name:
        clauses.append("period_name = ?")
        params.append(period_name)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""
        SELECT id, skf_code, cost_center_code, period_name, value, posted_by, posted_at
        FROM skf_values
        {where}
        ORDER BY skf_code, cost_center_code, period_name
        """,
        params,
    ).fetchall()
    return [
        {
            "id": str(r[0]), "skf_code": r[1], "cost_center_code": r[2],
            "period_name": r[3], "value": Decimal(str(r[4])),
            "posted_by": r[5], "posted_at": r[6],
        }
        for r in rows
    ]


def allocate_by_skf(
    conn: duckdb.DuckDBPyConnection,
    *,
    sender_cost_center: str,
    receiver_cost_centers: list[str],
    skf_code: str,
    period_name: str,
    total_amount: Decimal,
    secondary_cost_element_code: str = "SCE_ALLOC_943",
    cost_element_account_code: str = "943",
    posted_by: str,
) -> list[dict]:
    """Phân bổ tổng `total_amount` từ sender → các receivers theo tỷ lệ SKF.

    Trả về list các slot (cost_center, allocated) cho mỗi receiver.
    Đăng ký 1 journal entry tổng hợp qua secondary cost element.
    """
    if total_amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="total_amount phải > 0",
        )
    if not receiver_cost_centers:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Cần ít nhất 1 receiver cost center",
        )

    placeholders = ",".join("?" for _ in receiver_cost_centers)
    rows = conn.execute(
        f"""
        SELECT cost_center_code, value FROM skf_values
        WHERE skf_code = ? AND period_name = ?
          AND cost_center_code IN ({placeholders})
        """,
        [skf_code, period_name, *receiver_cost_centers],
    ).fetchall()
    skf_map = {r[0]: Decimal(str(r[1])) for r in rows}
    missing = [cc for cc in receiver_cost_centers if cc not in skf_map]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Thiếu SKF {skf_code}@{period_name} cho cost centers: {','.join(missing)}",
        )

    total_skf = sum(skf_map.values(), Decimal("0"))
    if total_skf == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Tổng SKF {skf_code} của các receivers = 0, không thể phân bổ",
        )

    allocations: list[dict] = []
    allocated_so_far = Decimal("0")
    for i, cc in enumerate(receiver_cost_centers):
        if i == len(receiver_cost_centers) - 1:
            # Last one gets remainder để tránh rounding drift
            allocated = total_amount - allocated_so_far
        else:
            allocated = (total_amount * skf_map[cc] / total_skf).quantize(Decimal("0.01"))
        allocations.append({
            "cost_center_code": cc,
            "skf_value": skf_map[cc],
            "allocated_amount": allocated,
        })
        allocated_so_far += allocated

    audit_service.log(
        conn, entity_type="skf_allocation",
        entity_id=f"{skf_code}/{period_name}/{sender_cost_center}",
        action="CREATE", performed_by=posted_by,
        new_value=str(total_amount),
        reason=f"SKF allocation {skf_code} from {sender_cost_center} to {len(receiver_cost_centers)} CCs",
    )
    return allocations
