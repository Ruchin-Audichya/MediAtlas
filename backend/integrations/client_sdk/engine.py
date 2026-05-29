"""MediAtlas Engine — the high-level, zero-ceremony client.

The plain ``MediAtlasClient`` is a transport-level SDK: you log in, you call
endpoints, you handle tokens. The Engine layers on top of it the experience an
AI app like MediFast actually wants:

- **Auto-discovery**: reads ``MEDIATLAS_BASE_URL`` (and optional
  ``MEDIATLAS_SERVICE_EMAIL`` / ``MEDIATLAS_SERVICE_PASSWORD``) from env.
- **Auto-connect**: lazily authenticates on the first call. No explicit ``login()``
  required from the consumer.
- **Auto-register-on-first-use**: if the service account does not yet exist on a
  fresh deployment, the engine attempts to register it and then logs in.
- **Token refresh**: caches access + refresh tokens; on 401 it transparently
  refreshes and retries once.
- **One-call sophisticated packet**: ``engine.context(q, lat, lon, city, also_taking=[...])``
  returns the full ``AIContextPacket`` from ``GET /ai/context``.
- **Composition still available**: granular methods are accessible via ``engine.client``.

This is the primary entry point we recommend in the integration guide.
"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any

from integrations.client_sdk.client import MediAtlasClient
from integrations.client_sdk.models import ClientConfig, JsonObject

logger = logging.getLogger(__name__)

DEFAULT_SERVICE_EMAIL = "medifast-service@mediatlas.local"
DEFAULT_SERVICE_PASSWORD = "MediFastServicePassword!2026"


class MediAtlasEngine:
    """High-level engine wrapping ``MediAtlasClient``.

    Usage (no explicit auth required):

        engine = MediAtlasEngine.from_env()
        packet = engine.context("Dolo", latitude=19.076, longitude=72.8777, city="Mumbai")

    Or with explicit configuration:

        engine = MediAtlasEngine(
            base_url="https://mediatlas.internal",
            service_email="my-app@mediatlas.local",
            service_password="...",
        )
    """

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        service_email: str | None = None,
        service_password: str | None = None,
        config: ClientConfig | None = None,
        auto_register: bool = True,
    ) -> None:
        resolved_base = base_url or os.getenv("MEDIATLAS_BASE_URL", "http://localhost:8000")
        if config is None:
            config = ClientConfig(base_url=resolved_base)
        else:
            # Preserve explicit config but ensure the base_url is set.
            config = config.model_copy(update={"base_url": config.base_url or resolved_base})

        self.client = MediAtlasClient(config)
        # API-key path. When set, this is preferred over username/password
        # because it skips the login dance entirely and survives Mongo blips
        # at the gateway (the auth path falls back to the env-CSV registry
        # when the DB is unavailable).
        self.api_key = api_key or os.getenv("MEDIATLAS_API_KEY")
        self.service_email = service_email or os.getenv(
            "MEDIATLAS_SERVICE_EMAIL", DEFAULT_SERVICE_EMAIL
        )
        self.service_password = service_password or os.getenv(
            "MEDIATLAS_SERVICE_PASSWORD", DEFAULT_SERVICE_PASSWORD
        )
        self.auto_register = auto_register
        self._auth_lock = threading.Lock()
        self._refresh_token: str | None = None
        self._authenticated = False
        # If we have an API key up front, install it on the underlying client
        # immediately so the very first call is already authenticated.
        if self.api_key:
            self.client.set_access_token(self.api_key)
            self._authenticated = True

    @classmethod
    def from_env(cls) -> MediAtlasEngine:
        """Build an engine entirely from environment variables.

        Reads, in preference order:

        - ``MEDIATLAS_API_KEY`` — recommended path for service consumers.
        - ``MEDIATLAS_BASE_URL`` — defaults to local-dev gateway.
        - ``MEDIATLAS_SERVICE_EMAIL`` / ``MEDIATLAS_SERVICE_PASSWORD`` — legacy
          username/password fallback for first-boot bootstraps.

        All are optional — sensible defaults match the local-dev bootstrap so
        MediFast can connect with zero config when running side-by-side.
        """
        return cls()

    # ----- the one call MediFast usually needs --------------------------------

    def context(
        self,
        q: str,
        latitude: float | None = None,
        longitude: float | None = None,
        radius_km: float = 5.0,
        city: str | None = None,
        also_taking: list[str] | None = None,
        include_availability: bool = True,
        include_drug: bool = True,
        include_interactions: bool = True,
        limit: int = 10,
    ) -> JsonObject:
        """Return the full sophisticated AI context packet for one query.

        This is the recommended entry point. It auto-authenticates on first use,
        refreshes the access token if it expires mid-session, and returns the
        single ``AIContextPacket`` shape. On full transport failure it returns
        the SDK's standard fallback envelope rather than raising.
        """
        params: dict[str, Any] = {
            "q": q,
            "radius_km": radius_km,
            "include_availability": include_availability,
            "include_drug": include_drug,
            "include_interactions": include_interactions,
            "limit": limit,
        }
        if latitude is not None:
            params["latitude"] = latitude
        if longitude is not None:
            params["longitude"] = longitude
        if city:
            params["city"] = city
        if also_taking:
            params["also_taking"] = ",".join(also_taking)
        return self._authenticated_get("/api/v1/ai/context", params)

    # ----- auto-connect plumbing ----------------------------------------------

    def _ensure_authenticated(self) -> None:
        if self._authenticated:
            return
        with self._auth_lock:
            if self._authenticated:
                return
            self._login_or_register()

    def _login_or_register(self) -> None:
        response = self.client.login(self.service_email, self.service_password)
        if isinstance(response, dict) and response.get("access_token"):
            self._refresh_token = response.get("refresh_token")
            self._authenticated = True
            return

        # Login failed. If auto-register is on, try registering the service
        # account, then log in again. If still failing, give up and let the
        # next call surface a fallback envelope.
        if self.auto_register:
            try:
                self.client.register(
                    self.service_email, self.service_password, role="Consumer"
                )
            except Exception:  # noqa: BLE001
                logger.exception("mediatlas_engine_register_failed")
            response = self.client.login(self.service_email, self.service_password)
            if isinstance(response, dict) and response.get("access_token"):
                self._refresh_token = response.get("refresh_token")
                self._authenticated = True
                return
        logger.warning("mediatlas_engine_authentication_failed")

    def _refresh(self) -> bool:
        # API keys are long-lived; there is no refresh token to rotate.
        if self.api_key:
            return False
        if not self._refresh_token:
            return False
        try:
            response = self.client._post(  # noqa: SLF001 -- intentional internal call
                "/api/v1/auth/refresh", {"refresh_token": self._refresh_token}
            )
        except Exception:  # noqa: BLE001
            return False
        if isinstance(response, dict) and response.get("access_token"):
            self.client.set_access_token(str(response["access_token"]))
            self._refresh_token = response.get("refresh_token") or self._refresh_token
            return True
        return False

    def _authenticated_get(self, endpoint: str, params: dict[str, Any]) -> JsonObject:
        self._ensure_authenticated()
        response = self.client._get(endpoint, params)  # noqa: SLF001 -- intentional internal call
        # If the response is a fallback envelope citing 401, try one refresh + retry.
        if (
            isinstance(response, dict)
            and response.get("status") == "unavailable"
            and "401" in str(response.get("reason", ""))
        ):
            if self._refresh():
                response = self.client._get(endpoint, params)  # noqa: SLF001
        return response

    # ----- lifecycle -----------------------------------------------------------

    def close(self) -> None:
        self.client.close()

    def __enter__(self) -> MediAtlasEngine:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()
