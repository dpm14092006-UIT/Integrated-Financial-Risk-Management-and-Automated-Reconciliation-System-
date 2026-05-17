from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any

import httpx
import psutil
from fastapi import APIRouter, Depends, HTTPException, status

from app.core.config import get_settings
from app.core.rbac import Role, require_role


router = APIRouter(
    prefix="/ml",
    tags=["model-management"],
    dependencies=[Depends(require_role(Role.FINANCE, Role.CFO, Role.ADMIN, Role.COMPLIANCE))],
)


def _pick(obj: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in obj:
            return obj[key]
    return default


def _to_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _detect_training_process() -> dict[str, Any]:
    current: dict[str, Any] = {
        "running": False,
        "pid": None,
        "target": None,
        "command": None,
    }

    for proc in psutil.process_iter(["pid", "cmdline", "create_time"]):
        try:
            cmdline = proc.info.get("cmdline") or []
            if not cmdline:
                continue
            joined = " ".join(cmdline)
            if "train_models.py" not in joined:
                continue

            target = None
            for idx, token in enumerate(cmdline):
                lowered = str(token).lower()
                if lowered == "--models-dir" and idx + 1 < len(cmdline):
                    models_dir = str(cmdline[idx + 1]).lower()
                    if "20m" in models_dir:
                        target = "20m"
                    elif "14m" in models_dir:
                        target = "14m"
                elif "models\\20m" in lowered or "models/20m" in lowered:
                    target = "20m"
                elif "models\\14m" in lowered or "models/14m" in lowered:
                    target = "14m"

            current = {
                "running": True,
                "pid": proc.info.get("pid"),
                "target": target,
                "command": joined,
                "started_at": proc.info.get("create_time"),
            }
            break
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    return current


def _build_model_catalog(
    history: dict[str, Any],
    report: dict[str, Any],
    engine: dict[str, Any],
    training: dict[str, Any],
) -> list[dict[str, Any]]:
    versions = _to_list(_pick(history, "phiên_bản", "phiÃªn_báº£n", default=[]))
    comparison_rows = _to_list(_pick(_pick(history, "tóm_tắt_so_sánh", "tÃ³m_táº¯t_so_sÃ¡nh", default={}), "bảng", "báº£ng", default=[]))
    comparison_by_version = {
        str(row.get("version")): row
        for row in comparison_rows
        if isinstance(row, dict) and row.get("version") is not None
    }

    active_version = str(report.get("model_version") or engine.get("model_version") or "unknown")
    active_test = _pick(report, "performance_metrics", default={}).get("test_set", {}) if isinstance(_pick(report, "performance_metrics", default={}), dict) else {}
    per_model_val_auc = _pick(_pick(report, "performance_metrics", default={}), "per_model_val_auc", default={})
    architecture = _pick(report, "architecture", default={})
    base_models = _to_list(_pick(architecture, "base_models", default=[])) if isinstance(architecture, dict) else []
    meta_model = _pick(architecture, "meta_model", default={}) if isinstance(architecture, dict) else {}

    catalog: list[dict[str, Any]] = []

    for version in versions:
        if not isinstance(version, dict):
            continue
        version_name = str(_pick(version, "version", default="Unknown"))
        performance = _pick(version, "hiệu_năng", "hiá»‡u_nÄƒng", default={})
        performance = performance if isinstance(performance, dict) else {}
        component_models = _pick(version, "mô_hình_thành_phần", "mÃ´_hÃ¬nh_thÃ nh_pháº§n", default=[])
        row_summary = comparison_by_version.get(version_name, {})

        catalog.append(
            {
                "type": "version",
                "name": version_name,
                "status": _pick(version, "trạng_thái", "tráº¡ng_thÃ¡i", default="Unknown"),
                "phase": _pick(version, "thời_điểm", "thá»i_Ä‘iá»ƒm", default=""),
                "description": _pick(version, "mô_tả", "mÃ´_táº£", default=""),
                "dataset": row_summary.get("dataset"),
                "latency": row_summary.get("latency") or performance.get("latency_ms") or performance.get("training_time"),
                "auc_roc": performance.get("auc_roc"),
                "f1_score": performance.get("f1_score"),
                "best_threshold": performance.get("best_threshold"),
                "precision": performance.get("precision_fraud"),
                "recall": performance.get("recall_fraud"),
                "source": "training_history",
                "is_active": active_version.endswith("20M") and "20M" in version_name,
                "is_training": bool(training.get("running"))
                and (
                    (training.get("target") == "20m" and "20M" in version_name)
                    or (training.get("target") == "14m" and "14M" in version_name)
                ),
                "component_count": len(component_models) if isinstance(component_models, list) else None,
            }
        )

    if base_models:
        for model in base_models:
            if not isinstance(model, dict):
                continue
            name = str(model.get("name") or "Unnamed model")
            short_key = name.lower().replace("classifier", "").replace("gradientboosting", "histgb")
            metric_key = (
                "extra_trees" if "extratrees" in short_key else
                "catboost" if "catboost" in short_key else
                "histgb" if "histgradientboosting" in short_key or "histgb" in short_key else
                "isolation_forest" if "isolationforest" in short_key else
                None
            )
            catalog.append(
                {
                    "type": "component",
                    "name": name,
                    "status": "Serving" if engine.get("running") else "Ready",
                    "phase": f"Layer {model.get('layer', '?')}",
                    "description": model.get("role") or "Base learner in active ensemble",
                    "dataset": report.get("model_version"),
                    "latency": model.get("training_time_seconds"),
                    "auc_roc": model.get("val_auc") or (per_model_val_auc.get(metric_key) if isinstance(per_model_val_auc, dict) and metric_key else None),
                    "f1_score": None,
                    "best_threshold": None,
                    "precision": None,
                    "recall": None,
                    "source": "v4_20m_report",
                    "is_active": True,
                    "is_training": bool(training.get("running")) and training.get("target") == "20m",
                    "artifact": model.get("file_artifact"),
                }
            )

    if isinstance(meta_model, dict) and meta_model:
        catalog.append(
            {
                "type": "component",
                "name": str(meta_model.get("name") or "Meta model"),
                "status": "Serving" if engine.get("running") else "Ready",
                "phase": f"Layer {meta_model.get('layer', '?')}",
                "description": meta_model.get("input") or "Stacking meta learner",
                "dataset": report.get("model_version"),
                "latency": None,
                "auc_roc": active_test.get("auc_roc"),
                "f1_score": active_test.get("f1_score"),
                "best_threshold": active_test.get("best_threshold"),
                "precision": active_test.get("precision"),
                "recall": active_test.get("recall"),
                "source": "v4_20m_report",
                "is_active": True,
                "is_training": bool(training.get("running")) and training.get("target") == "20m",
                "artifact": "meta_model.joblib",
            }
        )

    catalog.append(
        {
            "type": "component",
            "name": "Rule-based fallback",
            "status": "Always available",
            "phase": "Fallback",
            "description": report.get("fallback") or "Rule-based heuristic scorer if ML engine unavailable",
            "dataset": "N/A",
            "latency": "<1ms",
            "auc_roc": "N/A",
            "f1_score": "N/A",
            "best_threshold": None,
            "precision": None,
            "recall": None,
            "source": "training_history",
            "is_active": True,
            "is_training": False,
        }
    )

    return catalog


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Not found: {path.name}") from exc
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Invalid JSON: {path.name}") from exc


async def _fetch_engine_json(settings: Any, path: str) -> dict[str, Any]:
    """Proxy a GET request to the ai-engine and return parsed JSON."""
    async with httpx.AsyncClient(timeout=5.0) as client:
        response = await client.get(f"{settings.bentoml_url}/{path}")
        response.raise_for_status()
        return response.json()


@router.get("/reports")
async def list_reports() -> dict[str, Any]:
    """List all available ML reports from the ai-engine."""
    settings = get_settings()
    try:
        return await _fetch_engine_json(settings, "reports")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=exc.response.status_code, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"AI engine unavailable: {exc}") from exc


@router.get("/reports/validation")
async def report_validation() -> dict[str, Any]:
    """Validation report: confusion matrix, TP/FP/FN/TN, typology breakdown, error analysis."""
    settings = get_settings()
    try:
        return await _fetch_engine_json(settings, "reports/validation")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=exc.response.status_code, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"AI engine unavailable: {exc}") from exc


@router.get("/reports/robustness")
async def report_robustness() -> dict[str, Any]:
    """Robustness report: OOT validation, typology stress test, adversarial evasion, subgroup performance."""
    settings = get_settings()
    try:
        return await _fetch_engine_json(settings, "reports/robustness")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=exc.response.status_code, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"AI engine unavailable: {exc}") from exc


@router.get("/reports/explainability")
async def report_explainability() -> dict[str, Any]:
    """Explainability report: SHAP values, feature importance (built-in + permutation), per-model breakdown."""
    settings = get_settings()
    try:
        return await _fetch_engine_json(settings, "reports/explainability")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=exc.response.status_code, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"AI engine unavailable: {exc}") from exc


@router.get("/reports/monitoring")
async def report_monitoring() -> dict[str, Any]:
    """Monitoring report: PSI per feature, score drift baseline, latency benchmarks, alert volumes."""
    settings = get_settings()
    try:
        return await _fetch_engine_json(settings, "reports/monitoring")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=exc.response.status_code, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"AI engine unavailable: {exc}") from exc


@router.get("/reports/audit-trail")
async def report_audit_trail() -> dict[str, Any]:
    """Audit trail sample: per-transaction scoring decisions with top features and reviewer feedback schema."""
    settings = get_settings()
    try:
        return await _fetch_engine_json(settings, "reports/audit-trail")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=exc.response.status_code, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"AI engine unavailable: {exc}") from exc


@router.get("/reports/regulator")
async def report_regulator_package() -> dict[str, Any]:
    """Full regulatory compliance package: methodology, bias/fairness, limitations, change management."""
    settings = get_settings()
    try:
        return await _fetch_engine_json(settings, "reports/regulator")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=exc.response.status_code, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"AI engine unavailable: {exc}") from exc


@router.get("/reports/regulator/{doc_name}")
async def report_regulator_doc(doc_name: str) -> dict[str, Any]:
    """Individual regulator document. Available: methodology, bias-fairness, limitations, change-management, independent-validation, pipeline-documentation."""
    settings = get_settings()
    try:
        return await _fetch_engine_json(settings, f"reports/regulator/{doc_name}")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=exc.response.status_code, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"AI engine unavailable: {exc}") from exc


@router.get("/model-card")
async def model_card() -> dict[str, Any]:
    """Model card for V4-20M: architecture, dataset, features, performance, limitations, fairness, monitoring policy."""
    settings = get_settings()
    try:
        return await _fetch_engine_json(settings, "model-card")
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=exc.response.status_code, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"AI engine unavailable: {exc}") from exc


@router.get("/reports/feature-explorer")
async def report_feature_explorer() -> dict[str, Any]:
    """Feature explorer: feature importance rankings, SHAP global summary, permutation importance for all 18 features."""
    settings = get_settings()
    try:
        full = await _fetch_engine_json(settings, "reports/explainability")
        fi = full.get("feature_importance", {}) if isinstance(full.get("feature_importance"), dict) else {}
        shap = full.get("shap", {}) if isinstance(full.get("shap"), dict) else {}
        builtin = fi.get("builtin", {}) if isinstance(fi.get("builtin"), dict) else {}
        permutation = fi.get("permutation_importance", [])
        shap_global = shap.get("global_shap_importance", [])
        return {
            "builtin_importance": builtin,
            "permutation_importance": permutation,
            "ensemble_importance": builtin.get("ensemble_builtin_avg", []),
            "shap_importance": shap_global,
            "feature_count": len(permutation) or None,
            "model_version": full.get("model_version"),
            "generated_at": full.get("generated_at"),
        }
    except httpx.HTTPStatusError as exc:
        raise HTTPException(status_code=exc.response.status_code, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"AI engine unavailable: {exc}") from exc


@router.get("/training-history")
async def training_history() -> dict[str, Any]:
    """Training history + reports packaged with the backend (lightweight, no large artifacts)."""
    data_dir = Path(__file__).resolve().parents[2] / "data"
    history = _read_json(data_dir / "training_history.json")
    report_v4_20m = _read_json(data_dir / "v4_20m_report.json")
    return {"history": history, "reports": {"v4_20m": report_v4_20m}}


@router.get("/overview")
async def ml_overview() -> dict[str, Any]:
    data_dir = Path(__file__).resolve().parents[2] / "data"
    history = _read_json(data_dir / "training_history.json")
    report_v4_20m = _read_json(data_dir / "v4_20m_report.json")
    settings = get_settings()
    training = _detect_training_process()

    engine: dict[str, Any] = {
        "running": False,
        "url": settings.bentoml_url,
        "model_loaded": False,
        "model_version": None,
        "status": "offline",
    }

    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(f"{settings.bentoml_url}/health")
            response.raise_for_status()
            payload = response.json()
            engine.update(
                {
                    "running": True,
                    "status": payload.get("status", "ok"),
                    "model_loaded": bool(payload.get("model_loaded", False)),
                    "model_version": payload.get("model_version"),
                    "raw": payload,
                }
            )
    except Exception as exc:
        engine["error"] = repr(exc)

    versions = history.get("phiên_bản") or history.get("phiÃªn_báº£n") or []
    latest = versions[-1] if isinstance(versions, list) and versions else None
    model_catalog = _build_model_catalog(history, report_v4_20m, engine, training)

    return {
        "engine": engine,
        "training": training,
        "report": report_v4_20m,
        "model_catalog": model_catalog,
        "history_summary": {
            "updated_at": history.get("cập_nhật_lần_cuối") or history.get("cáº­p_nháº­t_láº§n_cuá»‘i"),
            "version_count": len(versions) if isinstance(versions, list) else 0,
            "latest_version": latest,
        },
    }


# ─────────────────────────────────────────────────────────────────────────────
# Model Registry / Lifecycle endpoints (Phase 3)
# ─────────────────────────────────────────────────────────────────────────────

import duckdb
from pydantic import BaseModel, Field

from app.core.dependencies import get_db
from app.core.rbac import get_current_user
from app.services import drift_monitor_service, ml_lifecycle_service


class ModelRegisterRequest(BaseModel):
    version: str = Field(..., min_length=3)
    model_dir: str
    auc: float | None = None
    f1: float | None = None
    notes: str | None = None


class ModelPromoteCanaryRequest(BaseModel):
    traffic_pct: int = Field(default=5, ge=1, le=50)


class ModelRollbackRequest(BaseModel):
    reason: str = Field(..., min_length=5)


class ThresholdUpdateRequest(BaseModel):
    threshold: float = Field(..., ge=0.0, le=1.0)


class FeedbackRequest(BaseModel):
    transaction_id: str
    analyst_decision: str = Field(..., description="TRUE_POSITIVE | FALSE_POSITIVE | TRUE_NEGATIVE | FALSE_NEGATIVE")
    notes: str | None = None


@router.get("/models", summary="List registered models")
async def list_registered_models(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    status_filter: str | None = None,
) -> list[dict]:
    return ml_lifecycle_service.list_models(conn, status_filter=status_filter)


@router.post("/models", status_code=status.HTTP_201_CREATED, summary="Register new CANDIDATE model")
async def register_model_endpoint(
    payload: ModelRegisterRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    return ml_lifecycle_service.register_model(
        conn,
        version=payload.version,
        model_dir=payload.model_dir,
        auc=payload.auc, f1=payload.f1, notes=payload.notes,
        registered_by=current_user["sub"],
    )


@router.patch("/models/{version}/promote/shadow", summary="Promote to SHADOW")
async def promote_shadow(
    version: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    return ml_lifecycle_service.promote_to_shadow(conn, version, promoted_by=current_user["sub"])


@router.patch("/models/{version}/promote/canary", summary="Promote to CANARY")
async def promote_canary(
    version: str,
    payload: ModelPromoteCanaryRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    return ml_lifecycle_service.promote_to_canary(
        conn, version, traffic_pct=payload.traffic_pct,
        promoted_by=current_user["sub"],
    )


@router.patch("/models/{version}/promote/production", summary="Promote to PRODUCTION")
async def promote_production(
    version: str,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    return ml_lifecycle_service.promote_to_production(
        conn, version, promoted_by=current_user["sub"]
    )


@router.patch("/models/{version}/rollback", summary="Emergency rollback to a previous model")
async def rollback_model(
    version: str,
    payload: ModelRollbackRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    return ml_lifecycle_service.rollback_to(
        conn, version,
        performed_by=current_user["sub"], reason=payload.reason,
    )


@router.get("/models/production/active", summary="Get currently-active PRODUCTION model")
async def get_active_production_model(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
) -> dict:
    model = ml_lifecycle_service.get_production_model(conn)
    if not model:
        raise HTTPException(404, "No PRODUCTION model registered")
    return model


# ── THRESHOLDS (SSOT) ─────────────────────────────────────────────────────────

@router.get("/thresholds", summary="List all risk thresholds (SSOT)")
async def list_thresholds_endpoint(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
) -> list[dict]:
    return ml_lifecycle_service.list_thresholds(conn)


@router.patch("/thresholds/{name}", summary="Update a risk threshold")
async def update_threshold_endpoint(
    name: str,
    payload: ThresholdUpdateRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    return ml_lifecycle_service.update_threshold(
        conn, name=name, threshold=payload.threshold,
        updated_by=current_user["sub"],
    )


# ── FEEDBACK LOOP ─────────────────────────────────────────────────────────────

@router.post("/feedback", status_code=status.HTTP_201_CREATED, summary="Submit analyst review feedback")
async def submit_feedback(
    payload: FeedbackRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    current_user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    return ml_lifecycle_service.submit_review_feedback(
        conn,
        transaction_id=payload.transaction_id,
        analyst_decision=payload.analyst_decision,
        reviewer=current_user["sub"],
        notes=payload.notes,
    )


@router.get("/feedback", summary="List recent feedback")
async def list_feedback_endpoint(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    decision_filter: str | None = None,
    limit: int = 100,
) -> list[dict]:
    return ml_lifecycle_service.list_feedback(
        conn, decision_filter=decision_filter, limit=limit
    )


@router.get("/feedback/metrics", summary="Aggregate precision/recall from analyst feedback")
async def feedback_metrics(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    days: int = 30,
) -> dict:
    return ml_lifecycle_service.get_feedback_metrics(conn, days=days)


# ── DRIFT MONITORING ──────────────────────────────────────────────────────────

@router.get("/drift", summary="Run drift check on recent risk_scores")
async def drift_check(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    window_hours: int = 1,
) -> dict:
    report = drift_monitor_service.hourly_drift_check(conn, window_hours=window_hours)
    drift_monitor_service.store_drift_report(conn, report)
    return {
        "psi": report.psi,
        "severity": report.severity,
        "sample_size": report.sample_size,
        "fallback_rate": report.fallback_rate,
        "score_level_distribution": report.score_level_distribution,
        "findings": report.findings,
        "window_start": report.window_start,
        "window_end": report.window_end,
    }


@router.get("/drift/history", summary="Recent drift check history")
async def drift_history(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    limit: int = 50,
) -> list[dict]:
    rows = conn.execute(
        """
        SELECT id, window_start, window_end, psi, severity,
               sample_size, fallback_rate, distribution_json, findings_json, created_at
        FROM drift_monitoring_runs
        ORDER BY window_end DESC LIMIT ?
        """,
        [limit],
    ).fetchall()
    return [
        {
            "id": str(r[0]),
            "window_start": r[1], "window_end": r[2],
            "psi": float(r[3]), "severity": r[4],
            "sample_size": r[5], "fallback_rate": float(r[6]),
            "distribution": json.loads(r[7]),
            "findings": json.loads(r[8]),
            "created_at": r[9],
        }
        for r in rows
    ]


# ═════════════════════════════════════════════════════════════════════════════
# Phase 4 Advanced AI endpoints
# ═════════════════════════════════════════════════════════════════════════════

from app.services import ai_advanced_service, ai_phase4_service
from decimal import Decimal


class DiversityCheckRequest(BaseModel):
    scores_by_model: dict[str, list[float]]
    decision_threshold: float = Field(default=0.5, ge=0.0, le=1.0)


class CounterfactualRequest(BaseModel):
    instance_features: dict[str, float]
    original_score: float
    target_threshold: float = 0.5
    direction: str = Field(default="DECREASE", description="DECREASE | INCREASE")
    immutable_features: list[str] = Field(default_factory=list)


class VietnamesePatternsRequest(BaseModel):
    transaction_id: str
    counterparty_account: str
    counterparty_bank: str | None = None
    amount: float
    currency: str = "VND"
    channel: str = "FIAT"
    raw_payload: dict[str, Any] | None = None


class AdversarialCheckRequest(BaseModel):
    counterparty_account: str
    amount: float
    currency: str = "VND"


class TemporalFeatureRequest(BaseModel):
    counterparty_account: str
    window_hours: int = 168
    max_sequence_length: int = 50


class BiometricsRequest(BaseModel):
    user_agent: str | None = None
    canvas_hash: str | None = None
    screen_resolution: str | None = None
    timezone_offset: int | None = None
    ip_address: str | None = None
    ip_country: str | None = None
    is_vpn: bool = False
    is_tor: bool = False
    keystroke_dwell_ms_avg: float | None = None
    keystroke_flight_ms_avg: float | None = None
    mouse_velocity_avg: float | None = None
    session_duration_seconds: int | None = None


class StreamingIngestRequest(BaseModel):
    account: str
    amount: float
    currency: str = "VND"


class ThresholdTuningRequest(BaseModel):
    historical_scores: list[float]
    historical_labels: list[int]
    n_trials: int = 30


class FederatedAggregateRequest(BaseModel):
    updates: list[dict]
    differential_privacy_epsilon: float = 1.0


# Gap 14: Ensemble diversity
@router.post("/diversity-check", summary="Ensemble diversity monitor (kappa, correlation)")
async def check_ensemble_diversity(
    payload: DiversityCheckRequest,
    _user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    report = ai_advanced_service.compute_ensemble_diversity(
        payload.scores_by_model,
        decision_threshold=payload.decision_threshold,
    )
    return {
        "sub_models": report.sub_models,
        "pairwise_kappa": report.pairwise_kappa,
        "pairwise_correlation": report.pairwise_correlation,
        "disagreement_rate": report.disagreement_rate,
        "avg_kappa": report.avg_kappa,
        "severity": report.severity,
        "findings": report.findings,
    }


# Gap 7: Counterfactual explanation
@router.post("/explain/counterfactual", summary="Generate counterfactual explanation")
async def explain_counterfactual(
    payload: CounterfactualRequest,
    _user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    """Generate 'what would change the decision?' explanation.

    Note: actual counterfactual requires a callable score function — for the
    HTTP API we use a simple linear surrogate based on instance features.
    Production deployments inject the real model.
    """
    def linear_surrogate(features: dict) -> float:
        # Stub: returns weighted sum normalized. Real deployment hooks the model.
        if not features:
            return 0.0
        return sum(features.values()) / max(len(features), 1)

    cf = ai_advanced_service.generate_counterfactual(
        payload.instance_features,
        original_score=payload.original_score,
        score_function=linear_surrogate,
        target_threshold=payload.target_threshold,
        direction=payload.direction,
        immutable_features=set(payload.immutable_features),
    )
    return {
        "original_score": cf.original_score,
        "target_score": cf.target_score,
        "changes": {k: {"original": v[0], "new": v[1]} for k, v in cf.changes.items()},
        "explanation_text": cf.explanation_text,
        "iterations": cf.iterations,
    }


# Gap 11: Vietnamese fraud patterns
@router.post("/patterns/vietnamese", summary="Detect Vietnamese-specific fraud patterns")
async def detect_vietnamese_patterns(
    payload: VietnamesePatternsRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    flags = ai_advanced_service.detect_all_vietnamese_patterns(
        conn,
        transaction_id=payload.transaction_id,
        counterparty_account=payload.counterparty_account,
        counterparty_bank=payload.counterparty_bank,
        amount=Decimal(str(payload.amount)),
        currency=payload.currency,
        channel=payload.channel,
        raw_payload=payload.raw_payload,
    )
    return {
        "transaction_id": payload.transaction_id,
        "flag_count": len(flags),
        "flags": [
            {
                "pattern": f.pattern, "severity": f.severity,
                "description": f.description, "evidence": f.evidence,
            }
            for f in flags
        ],
    }


# Gap 8: Fairness auditing
@router.get("/fairness", summary="Fairness audit per merchant segment")
async def fairness_audit(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _user: Annotated[dict, Depends(get_current_user)],
    segment_by: str = "merchant_code",
    days: int = 30,
    min_sample_per_segment: int = 20,
) -> dict:
    report = ai_advanced_service.compute_fairness_per_segment(
        conn, segment_by=segment_by, days=days,
        min_sample_per_segment=min_sample_per_segment,
    )
    return {
        "segment_by": report.segment_by,
        "segments": report.segments,
        "max_fp_rate_gap": report.max_fp_rate_gap,
        "max_fn_rate_gap": report.max_fn_rate_gap,
        "severity": report.severity,
        "findings": report.findings,
    }


# Gap 6: Active learning candidates
@router.get("/active-learning/candidates", summary="Pick uncertain transactions for analyst review")
async def active_learning_candidates(
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _user: Annotated[dict, Depends(get_current_user)],
    budget: int = 50,
    days: int = 7,
) -> list[dict]:
    return ai_advanced_service.select_active_learning_candidates(
        conn, budget=budget, days=days,
    )


# Gap 1: Adversarial detection
@router.post("/adversarial/check", summary="Check transaction for evasion attack signatures")
async def adversarial_check(
    payload: AdversarialCheckRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    result = ai_advanced_service.detect_evasion_attempt(
        conn,
        counterparty_account=payload.counterparty_account,
        amount=Decimal(str(payload.amount)),
        currency=payload.currency,
    )
    return {
        "is_adversarial": result.is_adversarial,
        "score": result.score,
        "indicators": result.indicators,
    }


# Gap 2: Temporal features
@router.post("/features/temporal", summary="Extract sequential/temporal features for an account")
async def get_temporal_features(
    payload: TemporalFeatureRequest,
    conn: Annotated[duckdb.DuckDBPyConnection, Depends(get_db)],
    _user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    feats = ai_phase4_service.extract_temporal_features(
        conn,
        counterparty_account=payload.counterparty_account,
        window_hours=payload.window_hours,
        max_sequence_length=payload.max_sequence_length,
    )
    anomaly = ai_phase4_service.temporal_anomaly_score(feats)
    return {
        "account": feats.account,
        "sequence_length": feats.sequence_length,
        "amount_sequence": feats.amount_sequence,
        "interval_sequence": feats.interval_sequence,
        "velocity_trend": feats.velocity_trend,
        "amount_volatility": feats.amount_volatility,
        "cyclic_hour_features": feats.cyclic_hour_features,
        "cyclic_dow_features": feats.cyclic_dow_features,
        "burst_score": feats.burst_score,
        "novelty_score": feats.novelty_score,
        "temporal_anomaly_score": anomaly,
    }


# Gap 5: Device biometrics
@router.post("/biometrics/score", summary="Compute device/behavioral risk score")
async def biometrics_score(
    payload: BiometricsRequest,
    _user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    fp = ai_phase4_service.DeviceFingerprint(**payload.model_dump())
    score, reasons = ai_phase4_service.compute_device_risk_score(fp)
    return {
        "device_risk_score": score,
        "reason_codes": reasons,
        "fingerprint_hash": ai_phase4_service.fingerprint_hash(fp),
    }


# Gap 4: Streaming feature store
@router.post("/streaming/ingest", summary="Ingest streaming transaction event")
async def streaming_ingest(
    payload: StreamingIngestRequest,
    _user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    store = ai_phase4_service.get_stream_store()
    store.ingest(account=payload.account, amount=payload.amount, currency=payload.currency)
    return {"status": "ingested", "account": payload.account}


@router.get("/streaming/features/{account}", summary="Get streaming window features for account")
async def streaming_features(
    account: str,
    _user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    store = ai_phase4_service.get_stream_store()
    return {"account": account, "features": store.get_features(account)}


# Gap 9: AutoML threshold tuning
@router.post("/automl/tune-threshold", summary="Random-search optimal decision threshold")
async def tune_threshold(
    payload: ThresholdTuningRequest,
    _user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    return ai_phase4_service.random_search_thresholds(
        payload.historical_scores, payload.historical_labels,
        n_trials=payload.n_trials,
    )


# Gap 13: Federated learning aggregation
@router.post("/federated/aggregate", summary="Aggregate federated model updates (FedAvg + DP)")
async def federated_aggregate(
    payload: FederatedAggregateRequest,
    _user: Annotated[dict, Depends(get_current_user)],
) -> dict:
    from datetime import datetime, timezone
    updates_list = [
        ai_phase4_service.FederatedUpdate(
            partner_id=u.get("partner_id", "unknown"),
            weights=u.get("weights", []),
            num_samples=u.get("num_samples", 0),
            submitted_at=datetime.now(timezone.utc),
        )
        for u in payload.updates
    ]
    try:
        agg, meta = ai_phase4_service.aggregate_federated_updates(
            updates_list,
            differential_privacy_epsilon=payload.differential_privacy_epsilon,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    return {"aggregated_weights": agg, "metadata": meta}
