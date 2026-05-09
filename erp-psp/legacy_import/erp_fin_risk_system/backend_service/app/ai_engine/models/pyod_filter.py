from typing import Any, Dict

from .base_model_runner import ModelRunnerBase


class SUODAnomalyDetector(ModelRunnerBase):
    def predict_score(self, features: Dict[str, Any]) -> float:
        return 0.0
