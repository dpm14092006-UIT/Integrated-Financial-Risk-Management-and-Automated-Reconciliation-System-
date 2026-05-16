from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any

import duckdb
import joblib
import numpy as np
from pydantic import BaseModel


class V4FeatureWeight(BaseModel):
    feature: str
    weight: float
    value: float
    direction: str


class V4Prediction(BaseModel):
    transaction_id: str
    score: float
    risk_level: str
    anomaly_score: float
    lgbm_score: float
    catboost_score: float
    feature_weights: list[V4FeatureWeight]
    model_version: str
    latency_ms: float
    explanation_text: str


class V4Runtime:
    def __init__(self, models_dir: str | Path, database_path: str | None = None) -> None:
        self.models_dir = Path(models_dir)
        self.manifest = json.loads((self.models_dir / "manifest.json").read_text(encoding="utf-8"))
        self.features = list(self.manifest.get("features", []))
        self.bundle: dict[str, Any] | None = None
        self.catboost = None
        self.histgb = None
        self.extra_trees = None
        self.anomaly = None
        self.meta_model = None
        self.meta_scaler = None
        self.best_threshold = float(self.manifest.get("best_threshold", 0.5))
        self._load_models()
        self.database_path = database_path
        self.conn: duckdb.DuckDBPyConnection | None = None
        if database_path and Path(database_path).exists():
            self.conn = duckdb.connect(database_path, read_only=True)

    def predict_transaction(self, txn: dict[str, Any]) -> V4Prediction:
        return self.predict_transactions([txn])[0]

    def predict_transactions(self, txns: list[dict[str, Any]]) -> list[V4Prediction]:
        if not txns:
            return []

        started = time.perf_counter()
        matrix = np.asarray([self._build_features(txn) for txn in txns], dtype=np.float32)
        row_count = matrix.shape[0]
        et_scores = (
            np.asarray(self.extra_trees.predict_proba(matrix), dtype=float)[:, 1]
            if self.extra_trees is not None
            else np.zeros(row_count, dtype=float)
        )
        cb_scores = (
            np.asarray(self.catboost.predict_proba(matrix), dtype=float)[:, 1]
            if self.catboost is not None
            else np.zeros(row_count, dtype=float)
        )
        hg_scores = (
            np.asarray(self.histgb.predict_proba(matrix), dtype=float)[:, 1]
            if self.histgb is not None
            else np.zeros(row_count, dtype=float)
        )
        anomaly_scores = self._predict_anomaly_batch(matrix)
        final_scores = self._predict_meta_batch(cb_scores, hg_scores, et_scores, anomaly_scores)
        latency_per_row_ms = (time.perf_counter() - started) * 1000 / max(row_count, 1)
        model_version = str(self.manifest.get("model_version", "ibm-v4.0"))

        predictions: list[V4Prediction] = []
        for idx, txn in enumerate(txns):
            feature_weights = self._top_feature_weights(matrix[idx])
            top_signal_text = ", ".join(weight.feature for weight in feature_weights[:3]) or "model inference"
            final_score = float(final_scores[idx])
            predictions.append(
                V4Prediction(
                    transaction_id=str(txn.get("transaction_id") or txn.get("txn_ref") or ""),
                    score=final_score,
                    risk_level=_risk_level(final_score),
                    anomaly_score=float(anomaly_scores[idx]),
                    lgbm_score=float(max(et_scores[idx], hg_scores[idx])),
                    catboost_score=float(cb_scores[idx]),
                    feature_weights=feature_weights,
                    model_version=model_version,
                    latency_ms=latency_per_row_ms,
                    explanation_text=f"Top signals: {top_signal_text}. Threshold={self.best_threshold:.4f}",
                )
            )
        return predictions

    def _load_models(self) -> None:
        ensemble_path = self.models_dir / "ensemble.joblib"
        if ensemble_path.exists():
            self.bundle = joblib.load(ensemble_path)
            self.features = list(self.bundle.get("features", self.features))
            meta_bundle = self.bundle["meta"]
            self.catboost = self.bundle.get("catboost")
            self.histgb = self.bundle.get("histgb")
            self.extra_trees = self.bundle.get("extra_trees")
            self.anomaly = self.bundle.get("anomaly")
            self.meta_model = meta_bundle["meta"]
            self.meta_scaler = meta_bundle["scaler"]
            self.best_threshold = float(meta_bundle.get("best_threshold", self.best_threshold))
            return

        from catboost import CatBoostClassifier

        catboost_path = self.models_dir / "catboost_model.cbm"
        histgb_path = self.models_dir / "histgb_model.joblib"
        meta_path = self.models_dir / "meta_model.joblib"
        if not catboost_path.exists() or not histgb_path.exists() or not meta_path.exists():
            raise FileNotFoundError(f"Missing required V4 artifacts in {self.models_dir}")

        self.catboost = CatBoostClassifier()
        self.catboost.load_model(str(catboost_path))
        self.histgb = joblib.load(histgb_path)

        extra_trees_path = self.models_dir / "extra_trees_model.joblib"
        anomaly_path = self.models_dir / "anomaly_detector.joblib"
        if extra_trees_path.exists():
            self.extra_trees = joblib.load(extra_trees_path)
        if anomaly_path.exists():
            self.anomaly = joblib.load(anomaly_path)

        meta_bundle = joblib.load(meta_path)
        self.meta_model = meta_bundle["meta"]
        self.meta_scaler = meta_bundle["scaler"]
        self.best_threshold = float(meta_bundle.get("best_threshold", self.best_threshold))

    def _predict_anomaly(self, vector: np.ndarray) -> float:
        return float(self._predict_anomaly_batch(vector)[0])

    def _predict_anomaly_batch(self, matrix: np.ndarray) -> np.ndarray:
        if self.anomaly is None:
            return np.zeros(matrix.shape[0], dtype=float)
        raw = np.asarray(-self.anomaly.decision_function(matrix), dtype=float)
        if raw.ndim == 0:
            raw = raw.reshape(1)
        return np.clip((raw + 0.5) / 1.0, 0.0, 1.0).astype(float)

    def _predict_meta(self, cb_score: float, hg_score: float, et_score: float, anomaly_score: float) -> float:
        return float(
            self._predict_meta_batch(
                np.asarray([cb_score], dtype=float),
                np.asarray([hg_score], dtype=float),
                np.asarray([et_score], dtype=float),
                np.asarray([anomaly_score], dtype=float),
            )[0]
        )

    def _predict_meta_batch(
        self,
        cb_scores: np.ndarray,
        hg_scores: np.ndarray,
        et_scores: np.ndarray,
        anomaly_scores: np.ndarray,
    ) -> np.ndarray:
        if self.meta_model is None or self.meta_scaler is None:
            return np.maximum.reduce([cb_scores, hg_scores, et_scores]).astype(float)

        n_expected = int(getattr(self.meta_scaler, "n_features_in_", 4))
        et_proxy = et_scores if self.extra_trees is not None else (cb_scores + hg_scores) / 2.0
        anomaly_proxy = anomaly_scores if self.anomaly is not None else np.zeros_like(cb_scores)
        meta_input = np.column_stack([et_proxy, cb_scores, hg_scores, anomaly_proxy])[:, :n_expected].astype(np.float32)
        return np.asarray(self.meta_model.predict_proba(self.meta_scaler.transform(meta_input)), dtype=float)[:, 1]

    def _build_features(self, txn: dict[str, Any]) -> list[float]:
        amount = float(txn.get("amount") or 0.0)
        currency = str(txn.get("currency") or "").upper()
        channel = str(txn.get("channel") or "").upper()
        counterparty_bank = str(txn.get("counterparty_bank") or "")
        counterparty_account = str(txn.get("counterparty_account") or "")
        merchant_code = str(txn.get("merchant_code") or "")
        direction = str(txn.get("direction") or "").upper()
        timestamp = str(txn.get("txn_date") or txn.get("timestamp") or "")

        payload = _parse_payload(txn.get("raw_payload"))
        amount_received = float(payload.get("amount_received") or payload.get("amount") or amount)
        from_bank = str(payload.get("from_bank") or payload.get("bank_code") or "")
        to_bank = str(payload.get("to_bank") or counterparty_bank or "")

        sender_key = counterparty_account if direction == "INBOUND" else (merchant_code or counterparty_account)
        receiver_key = merchant_code if direction == "INBOUND" else counterparty_account

        values: dict[str, float] = {
            "amount_log_norm": min(1.0, math.log1p(max(amount, 0.0)) / 25.0),
            "is_round_number": 1.0 if amount and (amount % 1000 == 0 or amount % 10000 == 0) else 0.0,
            "high_risk_channel": 1.0 if channel in {"CRYPTO", "BITCOIN"} else 0.0,
            "currency_risk": 1.0 if currency in {"BTC", "ETH", "USDT", "XMR", "BITCOIN", "ETHEREUM"} else 0.0,
            "is_cross_border": 1.0 if from_bank and to_bank and from_bank != to_bank else 0.0,
            "has_fx_conversion": 1.0 if abs(amount_received - amount) > (amount * 0.001) else 0.0,
            "fx_diff_ratio": abs(amount_received - amount) / (amount + 1e-9) if amount > 0 else 0.0,
            "is_high_value": 1.0 if amount >= 100_000_000 else 0.0,
            "sender_activity": 0.0,
            "sender_avg_log": 0.0,
            "sender_zscore": 0.0,
            "receiver_activity": 0.0,
            "bank_pair_freq": 0.0,
            "txn_count_1h": 0.0,
            "txn_count_24h": 0.0,
            "fan_out_ratio": 0.0,
            "circular_flag": 0.0,
            "amount_percentile_bank": 0.0,
        }

        # ── Prefer pre-computed aggregates from caller (single source of truth) ──
        # Backend should pass these in txn payload after computing on its own
        # DuckDB connection. Falls back to local query only if not provided AND
        # local DB connection exists. This eliminates train/serve skew where
        # DATABASE_PATH was unset and all aggregates silently became 0.
        aggregate_keys = [
            "sender_activity", "sender_avg_log", "sender_zscore",
            "receiver_activity", "bank_pair_freq", "txn_count_1h",
            "txn_count_24h", "fan_out_ratio", "circular_flag",
            "amount_percentile_bank",
        ]
        caller_provided_any = any(k in txn for k in aggregate_keys)
        if caller_provided_any:
            for k in aggregate_keys:
                if k in txn and txn[k] is not None:
                    try:
                        values[k] = float(txn[k])
                    except (TypeError, ValueError):
                        pass
        elif self.conn is not None and sender_key and timestamp:
            try:
                sender_count, sender_avg, sender_std = self.conn.execute(
                    """
                    SELECT COUNT(*), AVG(amount), STDDEV_POP(amount)
                    FROM transactions
                    WHERE merchant_code = ? OR counterparty_account = ?
                    """,
                    [sender_key, sender_key],
                ).fetchone()
                values["sender_activity"] = math.log1p(int(sender_count or 0))
                values["sender_avg_log"] = math.log1p(max(float(sender_avg or 0.0), 0.0))
                values["sender_zscore"] = (amount - float(sender_avg or 0.0)) / max(float(sender_std or 1.0), 1.0)

                receiver_count = self.conn.execute(
                    """
                    SELECT COUNT(*)
                    FROM transactions
                    WHERE merchant_code = ? OR counterparty_account = ?
                    """,
                    [receiver_key, receiver_key],
                ).fetchone()[0]
                values["receiver_activity"] = math.log1p(int(receiver_count or 0))

                if counterparty_bank:
                    bank_count = self.conn.execute(
                        "SELECT COUNT(*) FROM transactions WHERE counterparty_bank = ?",
                        [counterparty_bank],
                    ).fetchone()[0]
                    values["bank_pair_freq"] = math.log1p(int(bank_count or 0))

                values["txn_count_1h"] = float(
                    self.conn.execute(
                        """
                        SELECT COUNT(*)
                        FROM transactions
                        WHERE (merchant_code = ? OR counterparty_account = ?)
                          AND txn_date BETWEEN CAST(? AS TIMESTAMP) - INTERVAL '1 hour' AND CAST(? AS TIMESTAMP)
                        """,
                        [sender_key, sender_key, timestamp, timestamp],
                    ).fetchone()[0]
                    or 0
                )
                values["txn_count_24h"] = float(
                    self.conn.execute(
                        """
                        SELECT COUNT(*)
                        FROM transactions
                        WHERE (merchant_code = ? OR counterparty_account = ?)
                          AND txn_date BETWEEN CAST(? AS TIMESTAMP) - INTERVAL '24 hour' AND CAST(? AS TIMESTAMP)
                        """,
                        [sender_key, sender_key, timestamp, timestamp],
                    ).fetchone()[0]
                    or 0
                )
                unique_recipients = int(
                    self.conn.execute(
                        """
                        SELECT COUNT(DISTINCT COALESCE(counterparty_account, merchant_code))
                        FROM transactions
                        WHERE (merchant_code = ? OR counterparty_account = ?)
                          AND txn_date BETWEEN CAST(? AS TIMESTAMP) - INTERVAL '24 hour' AND CAST(? AS TIMESTAMP)
                        """,
                        [sender_key, sender_key, timestamp, timestamp],
                    ).fetchone()[0]
                    or 0
                )
                values["fan_out_ratio"] = unique_recipients / max(values["txn_count_24h"], 1.0)

                values["circular_flag"] = float(
                    bool(
                        self.conn.execute(
                            """
                            SELECT 1
                            FROM transactions
                            WHERE merchant_code = ?
                              AND counterparty_account = ?
                              AND txn_date BETWEEN CAST(? AS TIMESTAMP) - INTERVAL '48 hour' AND CAST(? AS TIMESTAMP)
                            LIMIT 1
                            """,
                            [receiver_key, sender_key, timestamp, timestamp],
                        ).fetchone()
                    )
                )

                if counterparty_bank:
                    le_count, total_count = self.conn.execute(
                        """
                        SELECT
                          SUM(CASE WHEN amount <= ? THEN 1 ELSE 0 END),
                          COUNT(*)
                        FROM transactions
                        WHERE counterparty_bank = ?
                        """,
                        [amount, counterparty_bank],
                    ).fetchone()
                    total = int(total_count or 0)
                    values["amount_percentile_bank"] = (int(le_count or 0) / total) if total else 0.0
            except Exception:
                pass

        values["sender_zscore"] = max(-10.0, min(10.0, values["sender_zscore"]))
        values["fan_out_ratio"] = max(0.0, min(1.0, values["fan_out_ratio"]))
        values["amount_percentile_bank"] = max(0.0, min(1.0, values["amount_percentile_bank"]))
        return [float(values.get(name, 0.0)) for name in self.features]

    def _top_feature_weights(self, vector: np.ndarray, top_n: int = 6) -> list[V4FeatureWeight]:
        """Return per-feature contribution using TreeSHAP for CatBoost.

        Falls back to |value|-based heuristic if SHAP fails. TreeSHAP gives
        SIGNED contributions (positive = pushes score up = increase_risk,
        negative = pushes score down = decrease_risk), which is what
        compliance auditors need.
        """
        # Try real TreeSHAP first
        shap_values = self._shap_values_for_vector(vector)
        if shap_values is not None:
            abs_shap = np.abs(shap_values)
            top_idx = np.argsort(abs_shap)[::-1][:top_n]
            # Normalize magnitudes for display weight (sum to 1)
            top_abs = abs_shap[top_idx]
            total = float(top_abs.sum())
            normalized = (top_abs / total) if total > 0 else np.zeros_like(top_abs)
            return [
                V4FeatureWeight(
                    feature=self.features[idx],
                    weight=round(float(normalized[pos]), 4),
                    value=round(float(vector[idx]), 4),
                    direction=(
                        "increase_risk" if shap_values[idx] > 0
                        else "decrease_risk" if shap_values[idx] < 0
                        else "neutral"
                    ),
                )
                for pos, idx in enumerate(top_idx)
            ]

        # Fallback: original |value|-based heuristic
        abs_values = np.abs(vector.astype(float))
        total = float(abs_values.sum())
        if total <= 0:
            weights = np.full_like(abs_values, 1.0 / max(len(abs_values), 1), dtype=float)
        else:
            weights = abs_values / total
        top_idx = np.argsort(weights)[::-1][:top_n]
        top_weights = weights[top_idx]
        top_weights = top_weights / max(float(top_weights.sum()), 1e-9)
        return [
            V4FeatureWeight(
                feature=self.features[idx],
                weight=round(float(top_weights[pos]), 4),
                value=round(float(vector[idx]), 4),
                direction="increase_risk" if vector[idx] > 0 else "neutral",
            )
            for pos, idx in enumerate(top_idx)
        ]

    def _shap_values_for_vector(self, vector: np.ndarray) -> np.ndarray | None:
        """Compute TreeSHAP values for a single feature vector using CatBoost.

        CatBoost has a native `get_feature_importance(type=ShapValues)` that
        returns Shapley contributions per feature without needing the `shap`
        library. Returns None on any failure to keep scoring robust.
        """
        if self.catboost is None:
            return None
        try:
            from catboost import Pool
            # CatBoost expects 2D input
            pool = Pool(data=vector.reshape(1, -1).astype(np.float32))
            shap_matrix = self.catboost.get_feature_importance(
                pool, type="ShapValues"
            )
            # shap_matrix shape: (1, n_features + 1) — last col is bias/expected_value
            if shap_matrix is None or shap_matrix.size == 0:
                return None
            return np.asarray(shap_matrix[0][:-1], dtype=float)
        except Exception:
            return None


def _parse_payload(raw_payload: Any) -> dict[str, Any]:
    if isinstance(raw_payload, dict):
        return raw_payload
    if isinstance(raw_payload, str) and raw_payload.strip():
        try:
            return json.loads(raw_payload)
        except Exception:
            return {}
    return {}


def _risk_level(score: float) -> str:
    if score >= 0.99:
        return "CRITICAL"
    if score >= 0.95:
        return "HIGH"
    if score >= 0.85:
        return "MEDIUM"
    return "LOW"
