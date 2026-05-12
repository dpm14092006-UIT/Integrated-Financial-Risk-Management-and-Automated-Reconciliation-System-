from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
from catboost import CatBoostClassifier


class CatBoostRiskModel:
    def __init__(self, feature_names: list[str] | None = None) -> None:
        self.feature_names = feature_names or []
        self.model = CatBoostClassifier(
            loss_function="Logloss",
            eval_metric="AUC",
            iterations=400,
            learning_rate=0.05,
            depth=6,
            random_seed=42,
            verbose=False,
            allow_writing_files=False,
        )

    def fit(self, X_train, y_train, X_val, y_val) -> "CatBoostRiskModel":
        self.model.fit(X_train, y_train, eval_set=(X_val, y_val), use_best_model=True, verbose=False)
        return self

    def predict_proba(self, X) -> np.ndarray:
        return self.model.predict_proba(X)[:, 1]

    def save(self, path: str) -> None:
        file_path = Path(path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, file_path)

    @classmethod
    def load(cls, path: str) -> "CatBoostRiskModel":
        return joblib.load(path)
