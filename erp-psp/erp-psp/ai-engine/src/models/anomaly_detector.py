from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
from pyod.models.ecod import ECOD
from sklearn.ensemble import IsolationForest


class AnomalyDetector:
    def __init__(self) -> None:
        self.detectors = {
            "ecod": ECOD(contamination=0.01),
            "isolation_forest": IsolationForest(
                contamination=0.01,
                n_estimators=200,
                random_state=42,
                n_jobs=1,
            ),
        }
        self.vote_thresholds: dict[str, float] = {}

    def fit(self, X: np.ndarray) -> "AnomalyDetector":
        for name, detector in self.detectors.items():
            detector.fit(X)
            scores = _raw_scores(name, detector, X)
            self.vote_thresholds[name] = float(np.quantile(scores, 0.99))
        return self

    def predict(self, X: np.ndarray) -> dict[str, np.ndarray]:
        votes = {}
        normalized_scores = []
        for name, detector in self.detectors.items():
            raw_scores = _raw_scores(name, detector, X)
            threshold = self.vote_thresholds.get(name, float(np.quantile(raw_scores, 0.99)))
            votes[name] = (raw_scores >= threshold).astype(int)
            normalized_scores.append(_minmax(raw_scores))

        vote_matrix = np.vstack(list(votes.values()))
        ensemble_vote = (vote_matrix.sum(axis=0) >= 1).astype(int)
        scores = np.mean(normalized_scores, axis=0)
        return {"is_anomaly": ensemble_vote, "anomaly_score": scores}

    def save(self, path: str) -> None:
        file_path = Path(path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, file_path)

    @classmethod
    def load(cls, path: str) -> "AnomalyDetector":
        return joblib.load(path)


def _minmax(values: np.ndarray) -> np.ndarray:
    values = np.asarray(values, dtype=float)
    min_value = float(np.min(values))
    max_value = float(np.max(values))
    if max_value == min_value:
        return np.zeros_like(values, dtype=float)
    return (values - min_value) / (max_value - min_value)


def _raw_scores(name: str, detector, X: np.ndarray) -> np.ndarray:
    if name == "isolation_forest":
        # IsolationForest returns lower values for more anomalous points.
        return -detector.score_samples(X)
    if hasattr(detector, "decision_function"):
        return detector.decision_function(X)
    return detector.decision_scores_
