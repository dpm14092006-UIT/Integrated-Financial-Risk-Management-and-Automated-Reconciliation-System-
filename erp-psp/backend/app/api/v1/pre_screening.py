from __future__ import annotations

from typing import Annotated, Any

import duckdb
from fastapi import APIRouter, Depends

from app.core.dependencies import get_db
from app.core.rbac import Role, require_role


router = APIRouter(
    prefix="/pre-screening",
    tags=["pre-screening"],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CFO, Role.COMPLIANCE, Role.ADMIN))],
)


def _rows_to_dicts(cursor: duckdb.DuckDBPyConnection) -> list[dict[str, Any]]:
    columns = [col[0] for col in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


@router.get("/overview")
async def pre_screening_overview(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
) -> dict[str, Any]:
    summary = conn.execute(
        """
        SELECT
          COUNT(*) AS total,
          SUM(CASE WHEN transaction_status IN ('BLOCKED', 'ON_HOLD') OR risk_status = 'BLOCKED' OR COALESCE(pre_screen_result, '') = 'BLOCK' THEN 1 ELSE 0 END) AS blocked,
          SUM(CASE WHEN COALESCE(risk_score, 0) >= 0.85 THEN 1 ELSE 0 END) AS critical,
          SUM(CASE WHEN COALESCE(risk_score, 0) >= 0.50 AND COALESCE(risk_score, 0) < 0.85 THEN 1 ELSE 0 END) AS review,
          SUM(CASE WHEN COALESCE(risk_score, 0) < 0.50 AND risk_status NOT IN ('BLOCKED', 'UNDER_REVIEW') THEN 1 ELSE 0 END) AS proceed,
          SUM(CASE WHEN risk_score IS NULL THEN 1 ELSE 0 END) AS unscored,
          AVG(risk_score) AS avg_score,
          MAX(risk_score) AS max_score
        FROM transactions
        """
    ).fetchone()

    active_blacklist = conn.execute(
        "SELECT COUNT(*) FROM blacklist_entries WHERE is_active = TRUE"
    ).fetchone()[0]

    by_channel = _rows_to_dicts(
        conn.execute(
            """
            SELECT channel, COUNT(*) AS total,
                   SUM(CASE WHEN risk_status = 'BLOCKED' OR COALESCE(risk_score, 0) >= 0.85 THEN 1 ELSE 0 END) AS flagged
            FROM transactions
            GROUP BY channel
            ORDER BY total DESC
            """
        )
    )

    recent = _rows_to_dicts(
        conn.execute(
            """
            SELECT
              txn_ref,
              txn_date,
              amount,
              currency,
              channel,
              direction,
              counterparty_bank,
              merchant_code,
              transaction_status,
              risk_status,
              risk_score,
              COALESCE(pre_screen_result,
                CASE
                  WHEN transaction_status IN ('BLOCKED', 'ON_HOLD') OR risk_status = 'BLOCKED' THEN 'BLOCK'
                  WHEN COALESCE(risk_score, 0) >= 0.50 OR risk_status = 'UNDER_REVIEW' THEN 'REVIEW'
                  ELSE 'PROCEED'
                END
              ) AS pre_screen_result,
              COALESCE(risk_reason_codes, '[]') AS risk_reason_codes
            FROM transactions
            ORDER BY
              CASE
                WHEN transaction_status IN ('BLOCKED', 'ON_HOLD') OR risk_status = 'BLOCKED' THEN 3
                WHEN COALESCE(risk_score, 0) >= 0.85 THEN 2
                WHEN COALESCE(risk_score, 0) >= 0.50 OR risk_status = 'UNDER_REVIEW' THEN 1
                ELSE 0
              END DESC,
              COALESCE(risk_score, 0) DESC,
              txn_date DESC
            LIMIT 25
            """
        )
    )

    blacklist = _rows_to_dicts(
        conn.execute(
            """
            SELECT entry_type, value, list_name, reason, severity, added_at
            FROM blacklist_entries
            WHERE is_active = TRUE
            ORDER BY
              CASE severity WHEN 'CRITICAL' THEN 3 WHEN 'HIGH' THEN 2 WHEN 'MEDIUM' THEN 1 ELSE 0 END DESC,
              added_at DESC
            LIMIT 10
            """
        )
    )

    return {
        "summary": {
            "total": int(summary[0] or 0),
            "blocked": int(summary[1] or 0),
            "critical": int(summary[2] or 0),
            "review": int(summary[3] or 0),
            "proceed": int(summary[4] or 0),
            "unscored": int(summary[5] or 0),
            "avg_score": float(summary[6] or 0),
            "max_score": float(summary[7] or 0),
            "active_blacklist": int(active_blacklist or 0),
        },
        "by_channel": by_channel,
        "recent": recent,
        "blacklist": blacklist,
    }
