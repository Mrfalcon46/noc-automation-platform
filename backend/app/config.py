"""
Centralized application configuration using Pydantic Settings.
All environment variables are validated and typed at startup.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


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
    SECRET_KEY: str = "default_insecure_development_secret_key_min_32_chars_long"
    ENCRYPTION_KEY: str = "jXL2rNMutTppQNsWCDBzDlrraJ0egugtRM81623S1Bc="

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
    WHATSAPP_GATEWAY_KEY: str = "noc_gateway_secret_key"
    WHATSAPP_INSTANCE_NAME: str = "noc-alerts"
    EVOLUTION_API_URL: str = "http://whatsapp-gateway:8080"
    EVOLUTION_API_KEY: str = "noc_gateway_secret_key"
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


@lru_cache
def get_settings() -> Settings:
    """Cached settings singleton — loaded once at startup."""
    return Settings()
