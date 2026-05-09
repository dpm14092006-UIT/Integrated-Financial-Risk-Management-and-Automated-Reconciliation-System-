from typing import Any, Dict

from .base_model_runner import ModelRunnerBase


class TabNetDeepClassifier(ModelRunnerBase):
    def predict_proba(self, features: Dict[str, Any]) -> float:
        return 0.0
