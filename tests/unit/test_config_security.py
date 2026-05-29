"""Tests for production-safety guards on configuration and rate limiting."""

from __future__ import annotations

import pytest

from shared.core.config import Settings
from shared.security.rate_limit import _unverified_subject


def test_weak_secret_rejected_in_production_like_env() -> None:
    settings = Settings(
        APP_ENV="production",
        JWT_SECRET_KEY="mediatlas-local-development-secret",
    )
    with pytest.raises(RuntimeError):
        settings.validate_runtime_secrets()


def test_short_secret_rejected_in_production_like_env() -> None:
    settings = Settings(APP_ENV="staging", JWT_SECRET_KEY="too-short")
    with pytest.raises(RuntimeError):
        settings.validate_runtime_secrets()


def test_strong_secret_accepted_in_production() -> None:
    settings = Settings(
        APP_ENV="production",
        JWT_SECRET_KEY="a" * 48,
    )
    settings.validate_runtime_secrets()  # should not raise


def test_local_env_allows_default_secret() -> None:
    settings = Settings(APP_ENV="local", JWT_SECRET_KEY="mediatlas-local-development-secret")
    settings.validate_runtime_secrets()  # should not raise


def test_unverified_subject_extracts_sub_claim() -> None:
    # token payload {"sub": "user-123"} base64url, signature irrelevant here
    import base64
    import json

    payload = base64.urlsafe_b64encode(json.dumps({"sub": "user-123"}).encode()).decode().rstrip("=")
    token = f"header.{payload}.signature"
    assert _unverified_subject(token) == "user-123"


def test_unverified_subject_handles_garbage() -> None:
    assert _unverified_subject("not-a-jwt") is None
    assert _unverified_subject("") is None
