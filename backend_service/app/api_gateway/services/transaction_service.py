import json
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from uuid import uuid4

from .scoring_service import ScoringService
from ..schemas.filters import TransactionFilters
from ..schemas.transactions import TransactionCreate
from ...core.duckdb_manager import transaction


class TransactionService:
    def __init__(self, scoring_service: ScoringService) -> None:
        self._scoring_service = scoring_service

    def create(self, conn, payload: TransactionCreate) -> Dict[str, Any]:
        data = payload.model_dump()
        tx_id = uuid4().hex
        created_at = datetime.utcnow()
        event_ts = self._parse_ts(data.get("event_ts"))

        with transaction(conn):
            conn.execute(
                """
                INSERT INTO transactions (
                    id, created_at, event_ts, sender_account, receiver_account, amount,
                    currency, reference, raw_payload_json, status, is_deleted,
                    is_laundering_oracle, deleted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    tx_id,
                    created_at,
                    event_ts,
                    data.get("sender_account"),
                    data.get("receiver_account"),
                    data.get("amount"),
                    data.get("currency"),
                    data.get("reference"),
                    self._dump_json(data.get("raw_payload")),
                    "INGESTED",
                    False,
                    data.get("is_laundering_oracle"),
                    None,
                ],
            )
            score = self._scoring_service.score(data)
            self._upsert_score(conn, tx_id, score)
            status = self._status_from_risk(score.get("risk_level"))
            conn.execute(
                "UPDATE transactions SET status = ? WHERE id = ?", [status, tx_id]
            )

        return self.get(conn, tx_id)

    def get(self, conn, tx_id: str) -> Optional[Dict[str, Any]]:
        sql, params = self._build_select_query(TransactionFilters(), tx_id=tx_id)
        rows, columns = self._fetch_rows(conn, sql, params)
        if not rows:
            return None
        return self._row_to_transaction(rows[0], columns)

    def list(self, conn, filters: TransactionFilters, apply_pagination: bool = True) -> Dict[str, Any]:
        sql, params = self._build_select_query(filters)
        count_sql, count_params = self._build_count_query(filters)

        if apply_pagination:
            sql += " LIMIT ? OFFSET ?"
            params.extend([filters.limit, filters.offset])

        rows, columns = self._fetch_rows(conn, sql, params)
        total = conn.execute(count_sql, count_params).fetchone()[0]
        items = [self._row_to_transaction(row, columns) for row in rows]
        return {"total": total, "items": items}

    def rescore(self, conn, tx_id: str, oracle_override: Optional[bool]) -> Optional[Dict[str, Any]]:
        payload = self._load_payload(conn, tx_id)
        if payload is None:
            return None
        if oracle_override is not None:
            payload["is_laundering_oracle"] = oracle_override

        with transaction(conn):
            score = self._scoring_service.score(payload)
            self._upsert_score(conn, tx_id, score)
            status = self._status_from_risk(score.get("risk_level"))
            conn.execute(
                "UPDATE transactions SET status = ? WHERE id = ?", [status, tx_id]
            )

        return self.get(conn, tx_id)

    def soft_delete(self, conn, tx_id: str) -> bool:
        deleted_at = datetime.utcnow()
        rows = conn.execute(
            """
            UPDATE transactions
            SET is_deleted = TRUE, status = ?, deleted_at = ?
            WHERE id = ?
            RETURNING id
            """,
            ["DELETED", deleted_at, tx_id],
        ).fetchall()
        return len(rows) > 0

    def _load_payload(self, conn, tx_id: str) -> Optional[Dict[str, Any]]:
        row = conn.execute(
            """
             SELECT event_ts, sender_account, receiver_account, amount, currency, reference,
                 raw_payload_json, is_laundering_oracle
            FROM transactions
            WHERE id = ?
            """,
            [tx_id],
        ).fetchone()
        if row is None:
            return None

        raw_payload = self._load_json(row[6])
        return {
            "event_ts": self._format_dt(row[0]),
            "sender_account": row[1],
            "receiver_account": row[2],
            "amount": row[3],
            "currency": row[4],
            "reference": row[5],
            "raw_payload": raw_payload,
            "is_laundering_oracle": row[7],
        }

    def _upsert_score(self, conn, tx_id: str, score: Dict[str, Any]) -> None:
        conn.execute("DELETE FROM risk_scores WHERE tx_id = ?", [tx_id])
        conn.execute(
            """
            INSERT INTO risk_scores (
                tx_id, scored_at, aml_score_0_100, anomaly_score_0_100, risk_level,
                is_laundering_oracle, reasons_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                tx_id,
                score.get("scored_at"),
                score.get("aml_score_0_100"),
                score.get("anomaly_score_0_100"),
                score.get("risk_level"),
                score.get("is_laundering_oracle"),
                self._dump_json(score.get("reasons")),
            ],
        )

    def _status_from_risk(self, risk_level: Optional[str]) -> str:
        if risk_level in {"MEDIUM", "HIGH", "CRITICAL"}:
            return "NEEDS_REVIEW"
        return "SCORED"

    def _build_select_query(
        self, filters: TransactionFilters, tx_id: Optional[str] = None
    ) -> Tuple[str, List[Any]]:
        select_fields = (
            "t.id, t.created_at, t.event_ts, t.sender_account, t.receiver_account, t.amount, "
            "t.currency, t.reference, t.raw_payload_json, t.status, t.is_deleted, "
            "r.scored_at AS risk_scored_at, r.aml_score_0_100, r.anomaly_score_0_100, "
            "r.risk_level, r.is_laundering_oracle, r.reasons_json"
        )
        sql = (
            "SELECT "
            + select_fields
            + " FROM transactions t LEFT JOIN risk_scores r ON t.id = r.tx_id"
        )
        where_clause, params = self._build_filters(filters)
        if tx_id:
            where_clause = (
                "WHERE t.id = ?" if not where_clause else where_clause + " AND t.id = ?"
            )
            params.append(tx_id)
        if where_clause:
            sql += " " + where_clause
        sql += " ORDER BY t.created_at DESC"
        return sql, params

    def _build_count_query(self, filters: TransactionFilters) -> Tuple[str, List[Any]]:
        sql = (
            "SELECT COUNT(*) FROM transactions t LEFT JOIN risk_scores r ON t.id = r.tx_id"
        )
        where_clause, params = self._build_filters(filters)
        if where_clause:
            sql += " " + where_clause
        return sql, params

    def _build_filters(self, filters: TransactionFilters) -> Tuple[str, List[Any]]:
        clauses: List[str] = []
        params: List[Any] = []

        if filters.status:
            clauses.append("t.status = ?")
            params.append(filters.status)
        if filters.risk_level:
            clauses.append("r.risk_level = ?")
            params.append(filters.risk_level)
        if not filters.include_deleted:
            clauses.append("(t.is_deleted IS NULL OR t.is_deleted = FALSE)")
        if filters.query:
            clauses.append(
                "(LOWER(t.reference) LIKE ? OR LOWER(t.sender_account) LIKE ? "
                "OR LOWER(t.receiver_account) LIKE ?)"
            )
            like = f"%{filters.query.lower()}%"
            params.extend([like, like, like])

        if not clauses:
            return "", params
        return "WHERE " + " AND ".join(clauses), params

    def _fetch_rows(
        self, conn, sql: str, params: List[Any]
    ) -> Tuple[List[Tuple[Any, ...]], List[str]]:
        cursor = conn.execute(sql, params)
        rows = cursor.fetchall()
        columns = [col[0] for col in cursor.description]
        return rows, columns

    def _row_to_transaction(self, row: Tuple[Any, ...], columns: List[str]) -> Dict[str, Any]:
        data = dict(zip(columns, row))
        risk = None
        if data.get("risk_scored_at") is not None:
            risk = {
                "scored_at": self._format_dt(data.get("risk_scored_at")),
                "aml_score_0_100": data.get("aml_score_0_100"),
                "anomaly_score_0_100": data.get("anomaly_score_0_100"),
                "risk_level": data.get("risk_level"),
                "is_laundering_oracle": data.get("is_laundering_oracle"),
                "reasons": self._load_json(data.get("reasons_json")),
            }

        return {
            "id": data.get("id"),
            "created_at": self._format_dt(data.get("created_at")),
            "event_ts": self._format_dt(data.get("event_ts")),
            "sender_account": data.get("sender_account"),
            "receiver_account": data.get("receiver_account"),
            "amount": data.get("amount"),
            "currency": data.get("currency"),
            "reference": data.get("reference"),
            "raw_payload": self._load_json(data.get("raw_payload_json")),
            "status": data.get("status"),
            "is_deleted": bool(data.get("is_deleted")),
            "risk": risk,
        }

    def _parse_ts(self, value: Optional[str]) -> Optional[datetime]:
        if not value:
            return None
        if isinstance(value, datetime):
            return value
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return None

    def _format_dt(self, value: Any) -> Optional[str]:
        if isinstance(value, datetime):
            return value.isoformat()
        return value

    def _dump_json(self, value: Any) -> Optional[str]:
        if value is None:
            return None
        return json.dumps(value)

    def _load_json(self, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, (dict, list)):
            return value
        try:
            return json.loads(value)
        except (TypeError, json.JSONDecodeError):
            return None
