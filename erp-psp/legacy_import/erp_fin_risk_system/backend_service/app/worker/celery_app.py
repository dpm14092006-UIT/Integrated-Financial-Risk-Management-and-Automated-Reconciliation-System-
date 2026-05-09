from typing import Optional

try:
    from celery import Celery
except ImportError:  # pragma: no cover
    Celery = None


class CeleryAppFactory:
    def create_app(self, broker_url: str, backend_url: str) -> "Celery":
        if Celery is None:
            raise RuntimeError("Celery is not installed")
        return Celery("erp_fin_risk_system", broker=broker_url, backend=backend_url)

    def safe_create_app(self, broker_url: str, backend_url: str) -> Optional["Celery"]:
        try:
            return self.create_app(broker_url, backend_url)
        except RuntimeError:
            return None
