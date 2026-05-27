class MediAtlasClientError(Exception):
    """Base client SDK exception."""


class MediAtlasCircuitOpen(MediAtlasClientError):
    """Raised internally when the circuit breaker is open."""

