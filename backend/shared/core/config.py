from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = Field(default="local", alias="APP_ENV")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    mongo_uri: str = Field(default="mongodb://localhost:27017", alias="MONGO_URI")
    mongo_db: str = Field(default="mediatlas", alias="MONGO_DB")

    postgres_dsn: str = Field(
        default="postgresql+asyncpg://mediatlas:mediatlas@localhost:5432/mediatlas",
        alias="POSTGRES_DSN",
    )

    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")
    redis_stream_inventory: str = Field(default="inventory.events", alias="REDIS_STREAM_INVENTORY")
    redis_stream_dlq: str = Field(default="inventory.events.dlq", alias="REDIS_STREAM_DLQ")
    redis_stream_webhooks: str = Field(default="webhook.deliveries", alias="REDIS_STREAM_WEBHOOKS")

    chroma_host: str = Field(default="localhost", alias="CHROMA_HOST")
    chroma_port: int = Field(default=8001, alias="CHROMA_PORT")

    api_rate_limit: str = Field(default="120/minute", alias="API_RATE_LIMIT")
    default_page_size: int = Field(default=50, alias="DEFAULT_PAGE_SIZE")
    max_page_size: int = Field(default=200, alias="MAX_PAGE_SIZE")
    jwt_secret_key: str = Field(default="mediatlas-local-development-secret", alias="JWT_SECRET_KEY")
    jwt_algorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    access_token_minutes: int = Field(default=30, alias="ACCESS_TOKEN_MINUTES")
    refresh_token_days: int = Field(default=14, alias="REFRESH_TOKEN_DAYS")

    pharmacy_seed: int = Field(default=271828, alias="PHARMACY_SEED")
    inventory_seed: int = Field(default=314159, alias="INVENTORY_SEED")

    # MediFast / generic service-key registry.
    # CSV of ``name:sha256_fingerprint_hex:role`` records. The fingerprint is
    # ``sha256(plaintext_key)`` hex-encoded; the plaintext key itself is never
    # stored on this side. Empty by default so the service starts cleanly with
    # no service consumers configured.
    mediatlas_service_keys: str = Field(default="", alias="MEDIATLAS_SERVICE_KEYS")

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def is_production_like(self) -> bool:
        return self.app_env.lower() not in {"local", "test", "ci", "dev", "development"}

    def validate_runtime_secrets(self) -> None:
        """Fail fast when running in a production-like env with weak secrets.

        Local/test environments keep working with the convenient default so the
        developer experience stays one-command. Anything else must supply a
        strong ``JWT_SECRET_KEY`` or the service refuses to start, preventing a
        silently-insecure deploy.
        """
        weak_defaults = {
            "mediatlas-local-development-secret",
            "replace-with-a-long-random-secret",
            "",
        }
        if self.is_production_like and (
            self.jwt_secret_key in weak_defaults or len(self.jwt_secret_key) < 32
        ):
            raise RuntimeError(
                "JWT_SECRET_KEY must be set to a strong value (>=32 chars) when "
                f"APP_ENV is '{self.app_env}'. Refusing to start with a default secret."
            )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
