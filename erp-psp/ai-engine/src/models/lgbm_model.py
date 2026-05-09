from __future__ import annotations

from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np


class LGBMClassifier:
    params = {
        "objective": "binary",
        "metric": ["binary_logloss", "auc"],
        "is_unbalance": True,
        "num_leaves": 63,
        "min_child_samples": 20,
        "learning_rate": 0.05,
        "n_estimators": 500,
        "early_stopping_rounds": 50,
        "verbose": -1,
        "random_state": 42,
    }

    def __init__(self, feature_names: list[str] | None = None) -> None:
        self.feature_names = feature_names or []
        self.model = lgb.LGBMClassifier(**self.params)

    def fit(self, X_train, y_train, X_val, y_val) -> "LGBMClassifier":
        self.model.fit(
            X_train,
            y_train,
            eval_set=[(X_val, y_val)],
            eval_metric=["binary_logloss", "auc"],
            callbacks=[lgb.early_stopping(self.params["early_stopping_rounds"], verbose=False)],
        )
        return self

    def predict_proba(self, X) -> np.ndarray:
        return self.model.predict_proba(X)[:, 1]

    def get_feature_importance(self) -> dict[str, float]:
        names = self.feature_names or [f"feature_{i}" for i in range(self.model.n_features_in_)]
        importances = self.model.feature_importances_
        return {name: float(value) for name, value in zip(names, importances, strict=False)}

    def save(self, path: str) -> None:
        file_path = Path(path)
        file_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self, file_path)

    @classmethod
    def load(cls, path: str) -> "LGBMClassifier":
        return joblib.load(path)
