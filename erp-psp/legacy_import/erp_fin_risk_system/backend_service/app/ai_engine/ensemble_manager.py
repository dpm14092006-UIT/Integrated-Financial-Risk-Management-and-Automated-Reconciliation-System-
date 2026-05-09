from typing import Any, Dict

from .models.lightgbm_runner import LightGBMFastClassifier
from .models.pyod_filter import SUODAnomalyDetector
from .models.tabnet_runner import TabNetDeepClassifier


class StackingEnsembleCoordinator:
    def __init__(
        self,
        anomaly_detector: SUODAnomalyDetector,
        lightgbm_model: LightGBMFastClassifier,
        tabnet_model: TabNetDeepClassifier,
    ) -> None:
        self._anomaly_detector = anomaly_detector
        self._lightgbm_model = lightgbm_model
        self._tabnet_model = tabnet_model

    def predict(self, features: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "anomaly_score": self._anomaly_detector.predict_score(features),
            "lightgbm_score": self._lightgbm_model.predict_proba(features),
            "tabnet_score": self._tabnet_model.predict_proba(features),
        }
