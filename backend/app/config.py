"""
Centralized application configuration using Pydantic Settings.
All environment variables are validated and typed at startup.

Production-hardening (C-2 / M-1):
  - SECRET_KEY and ENCRYPTION_KEY are REQUIRED and validated at startup.
    The application fails fast with a clear message instead of silently
    using an insecure default.
"""

from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Values that must never be accepted as real secrets.
# The old shipped defaults are listed here so deployments that still rely on
# them fail fast instead of running with forged-able JWT / decrypt-able vaults.
_INSECURE_SECRETS = {
    "",
    "change-me",
    "change-me-to-a-random-string-at-least-32-chars-long",
    "default_insecure_development_secret_key_min_32_chars_long",
    "jXL2rNMutTppQNsWCDBzDlrraJ0egugtRM81623S1Bc=",
    "change-me-generate-with-fernet",
}


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Application ──────────────────────────────────────────────
    APP_NAME: str = "NOC Automation Platform"
    DEBUG: bool = False
    SECRET_KEY: str = ""  # REQUIRED: >= 32 chars, e.g. `python -c "import secrets; print(secrets.token_urlsafe(48))"`
    ENCRYPTION_KEY: str = ""  # REQUIRED: `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`

    # ── CORS (comma-separated list of allowed origins) ───────────
    CORS_ORIGINS: str = (
        "http://localhost:3000,"
        "http://127.0.0.1:3000,"
        "http://localhost:5173,"
        "http://127.0.0.1:5173"
    )

    # ── WhatsApp webhook shared secret (C-5) ─────────────────────
    WEBHOOK_SECRET: str = ""  # REQUIRED in production: shared with Evolution API sender

    # ── Login brute-force protection (C-6) ────────────────────────
    LOGIN_RATE_LIMIT_PER_MINUTE: int = 10

    # ── Database (Async — FastAPI) ───────────────────────────────
    DATABASE_ASYNC_URL: str = "postgresql+asyncpg://noc_admin:noc_secure_pass_2026@db:5432/noc_platform"

    # ── Database (Sync — Celery, CLI, Alembic) ───────────────────
    DATABASE_SYNC_URL: str = "postgresql://noc_admin:noc_secure_pass_2026@db:5432/noc_platform"

    # ── Redis Broker (Celery queues — noeviction) ────────────────
    CELERY_BROKER_URL: str = "redis://redis-broker:6379/0"

    # ── Redis Cache (App data, WebSockets — LRU eviction) ────────
    CACHE_REDIS_URL: str = "redis://redis-cache:6379/0"

    # ── JWT Authentication ───────────────────────────────────────
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # ── LibreNMS Integration ─────────────────────────────────────
    LIBRENMS_URL: str = ""
    LIBRENMS_TOKEN: str = ""
    ALERT_POLL_INTERVAL_SECONDS: int = 60
    DEVICE_SYNC_INTERVAL_SECONDS: int = 300

    # ── WhatsApp Gateway (Evolution API) ─────────────────────────
    WHATSAPP_GATEWAY_URL: str = "http://whatsapp-gateway:8080"
    WHATSAPP_GATEWAY_KEY: str = "wh_sec_dev_gateway_key_32_chars_minimum"
    WHATSAPP_INSTANCE_NAME: str = "noc-alerts"
    EVOLUTION_API_URL: str = "http://whatsapp-gateway:8080"
    EVOLUTION_API_KEY: str = "wh_sec_dev_gateway_key_32_chars_minimum"
    EVOLUTION_INSTANCE_NAME: str = "noc-alerts"

    # ── Email Fallback (SMTP) ────────────────────────────────────
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "noc@localhost"
    SMTP_USE_TLS: bool = True

    # ── Celery Worker Safety (Contract C4) ───────────────────────
    CELERY_VISIBILITY_TIMEOUT: int = 21600  # 6 hours
    DEVICE_LOCK_TTL_SECONDS: int = 3600     # 1 hour per-device lock

    @model_validator(mode="after")
    def _validate_production_secrets(self) -> "Settings":
        """Fail fast when insecure/placeholder secrets are used (C-2)."""
        if self.SECRET_KEY in _INSECURE_SECRETS or len(self.SECRET_KEY) < 32:
            raise ValueError(
                "SECRET_KEY must be set to a strong random value (>= 32 chars) via environment. "
                'Generate with: python -c "import secrets; print(secrets.token_urlsafe(48))"'
            )
        if self.ENCRYPTION_KEY in _INSECURE_SECRETS:
            raise ValueError(
                "ENCRYPTION_KEY must be a valid Fernet key via environment. Generate with: "
                'python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"'
            )
        # Validate WhatsApp gateway key is not a placeholder (C-6 hardening)
        _insecure_gateway_keys = {"", "noc_gateway_secret_key", "change-me", "your-api-key"}
        if not self.DEBUG and (self.WHATSAPP_GATEWAY_KEY in _insecure_gateway_keys or self.WHATSAPP_GATEWAY_KEY.startswith("wh_sec_dev")):
            raise ValueError(
                "WHATSAPP_GATEWAY_KEY must be set to a strong random value in production. "
                'Generate with: python -c "import secrets; print(secrets.token_urlsafe(32))"'
            )
        elif self.WHATSAPP_GATEWAY_KEY in _insecure_gateway_keys:
            raise ValueError(
                "WHATSAPP_GATEWAY_KEY cannot be a known insecure placeholder. "
                'Generate with: python -c "import secrets; print(secrets.token_urlsafe(32))"'
            )
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        """Parsed CORS allowed origins."""
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Cached settings singleton — loaded once at startup."""
    return Settings()

