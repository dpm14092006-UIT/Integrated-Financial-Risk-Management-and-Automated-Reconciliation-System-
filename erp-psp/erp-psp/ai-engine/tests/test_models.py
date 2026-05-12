from __future__ import annotations

import numpy as np

from src.models.anomaly_detector import AnomalyDetector
from src.models.meta_model import MetaModel
from src.models.stacking_ensemble import extract_top_features


class _StubTreeModel:
    def __init__(self, values: np.ndarray):
        self.values = values


def test_anomaly_detector_without_deep_dependencies() -> None:
    model = AnomalyDetector()
    assert set(model.detectors.keys()) == {"ecod", "isolation_forest"}

    X = np.array(
        [
            [0.1, 1.0, 0.0],
            [0.2, 1.1, 0.0],
            [9.5, 8.9, 1.0],
        ],
        dtype=np.float32,
    )
    model.fit(X)
    result = model.predict(X)

    assert result["anomaly_score"].shape == (3,)
    assert result["is_anomaly"].shape == (3,)


def test_meta_model_fit_and_predict() -> None:
    X = np.array(
        [
            [0.1, 0.2, 0.3],
            [0.2, 0.1, 0.4],
            [0.8, 0.7, 0.9],
            [0.9, 0.8, 0.85],
        ],
        dtype=np.float32,
    )
    y = np.array([0, 0, 1, 1], dtype=np.int64)
    model = MetaModel(feature_names=["a", "b", "c"]).fit(X, y)
    scores = model.predict_proba(X)
    assert scores.shape == (4,)
    assert np.all(scores >= 0)
    assert np.all(scores <= 1)


def test_extract_top_features_normalizes_weights(monkeypatch) -> None:
    lgbm_values = np.array([[0.4, -0.2, 0.1]], dtype=float)
    catboost_values = np.array([[0.2, -0.3, 0.2]], dtype=float)

    class _Explainer:
        def __init__(self, values: np.ndarray):
            self.values = values

        def shap_values(self, _model_input):
            return self.values

    def _fake_tree_explainer(model):
        return _Explainer(model.values)

    monkeypatch.setattr("src.models.stacking_ensemble.shap.TreeExplainer", _fake_tree_explainer)

    result = extract_top_features(
        lgbm_model=_StubTreeModel(lgbm_values),
        catboost_model=_StubTreeModel(catboost_values),
        model_input=np.array([[1.0, 2.0, 3.0]], dtype=np.float32),
        feature_names=["f1", "f2", "f3"],
        feature_values=np.array([1.0, 2.0, 3.0], dtype=np.float32),
        n=3,
    )

    assert len(result) == 3
    total = sum(item.weight for item in result)
    assert np.isclose(total, 1.0, atol=1e-3)
