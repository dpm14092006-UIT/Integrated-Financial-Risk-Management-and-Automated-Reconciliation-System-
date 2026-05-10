from typing import Any, Dict


class BentoService:
    def __init__(self, model_runner) -> None:
        self._model_runner = model_runner

    def predict(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._model_runner.predict(payload)
