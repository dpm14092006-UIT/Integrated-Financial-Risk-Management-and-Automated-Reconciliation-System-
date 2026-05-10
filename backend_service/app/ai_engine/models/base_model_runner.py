from typing import Any, Dict


class ModelRunnerBase:
    def __init__(self) -> None:
        self._model_path: str = ""

    def load(self, path: str) -> None:
        self._model_path = path

    def predict(self, features: Dict[str, Any]) -> Dict[str, Any]:
        return {}
