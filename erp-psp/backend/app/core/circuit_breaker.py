"""Circuit breaker for external service calls (e.g. AI engine).

States:
- CLOSED: normal — requests pass through
- OPEN: too many recent failures — short-circuit to fallback immediately
- HALF_OPEN: after cooldown, allow 1 probe request to test recovery

Used by risk_service to fail fast when AI engine is down, avoiding repeated
timeout penalties that would block the entire scoring pipeline.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass


@dataclass
class CircuitBreakerConfig:
    failure_threshold: int = 5
    """Number of consecutive failures before tripping OPEN."""
    cooldown_seconds: float = 30.0
    """Seconds to stay OPEN before trying HALF_OPEN probe."""


class CircuitBreaker:
    """Thread-safe circuit breaker with CLOSED → OPEN → HALF_OPEN → CLOSED cycle."""

    def __init__(self, name: str, config: CircuitBreakerConfig | None = None) -> None:
        self.name = name
        self.config = config or CircuitBreakerConfig()
        self._state = "CLOSED"
        self._consecutive_failures = 0
        self._opened_at: float = 0.0
        self._lock = threading.Lock()

    @property
    def state(self) -> str:
        return self._state

    def allow_request(self) -> bool:
        """Return True if request should be attempted, False if short-circuit."""
        with self._lock:
            if self._state == "CLOSED":
                return True
            now = time.monotonic()
            if self._state == "OPEN":
                if now - self._opened_at >= self.config.cooldown_seconds:
                    # Cooldown elapsed → probe with HALF_OPEN
                    self._state = "HALF_OPEN"
                    return True
                return False
            # HALF_OPEN: only allow one probe at a time
            return True

    def record_success(self) -> None:
        with self._lock:
            self._consecutive_failures = 0
            if self._state in ("HALF_OPEN", "OPEN"):
                self._state = "CLOSED"

    def record_failure(self) -> None:
        with self._lock:
            self._consecutive_failures += 1
            if self._state == "HALF_OPEN":
                # Probe failed — back to OPEN
                self._state = "OPEN"
                self._opened_at = time.monotonic()
            elif self._consecutive_failures >= self.config.failure_threshold:
                self._state = "OPEN"
                self._opened_at = time.monotonic()


# Singleton for AI engine calls
ai_engine_breaker = CircuitBreaker(
    name="ai_engine",
    config=CircuitBreakerConfig(failure_threshold=5, cooldown_seconds=30.0),
)
