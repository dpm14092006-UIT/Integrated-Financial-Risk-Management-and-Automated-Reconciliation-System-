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
