from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression


class MetaModel:
    def __init__(self, feature_names: list[str] | None = None) -> None:
        self.feature_names = feature_names or []
        self.model = LogisticRegression(
            C=1.0,
            solver="lbfgs",
            max_iter=1000,
            class_weight="balanced",
            random_state=42,
        )

    def fit(self, X_train, y_train) -> "MetaModel":
        self.model.fit(X_train, y_train)
        return self

    def predict_proba(self, X) -> np.ndarray:
        return self.model.predict_proba(X)[:, 1]

    def save(self, path: str) -> None:
        file_path = Path(path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, file_path)

    @classmethod
    def load(cls, path: str) -> "MetaModel":
        return joblib.load(path)
