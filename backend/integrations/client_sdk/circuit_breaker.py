from dataclasses import dataclass
from time import monotonic

from integrations.client_sdk.exceptions import MediAtlasCircuitOpen


@dataclass
class CircuitBreaker:
    failure_threshold: int
    reset_seconds: float
    failures: int = 0
    opened_at: float | None = None

    def before_request(self) -> None:
        if self.opened_at is None:
            return
        if monotonic() - self.opened_at >= self.reset_seconds:
            self.failures = 0
            self.opened_at = None
            return
        raise MediAtlasCircuitOpen("MediAtlas circuit breaker is open")

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.failure_threshold:
            self.opened_at = monotonic()
