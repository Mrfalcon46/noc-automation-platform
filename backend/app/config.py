"""
Centralized application configuration using Pydantic Settings.
All environment variables are validated and typed at startup.

Production-hardening (C-2 / M-1):
  - SECRET_KEY and ENCRYPTION_KEY are REQUIRED and validated at startup.
    The application fails fast with a clear message instead of silently
    using an insecure default.
"""

from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Preload .env from root, backend, and current directory
_current_dir = Path(__file__).resolve().parent
_backend_dir = _current_dir.parent
_project_root = _backend_dir.parent

for _env_path in (_project_root / ".env", _backend_dir / ".env", Path(".env"), Path("../.env")):
    if _env_path.exists():
        load_dotenv(_env_path, override=False)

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
        env_file=(".env", "../.env", "backend/.env", "../backend/.env"),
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
        "http://localhost,"
        "http://127.0.0.1,"
        "http://localhost:80,"
        "http://127.0.0.1:80,"
        "http://localhost:3000,"
        "http://127.0.0.1:3000,"
        "http://localhost:5173,"
        "http://127.0.0.1:5173"
    )

    # ── WhatsApp webhook shared secret (C-5) ─────────────────────
    WEBHOOK_SECRET: str = ""  # REQUIRED in production: custom webhook verification secret

    # ── Login brute-force protection (C-6) ────────────────────────
    LOGIN_RATE_LIMIT_PER_MINUTE: int = 10

    # ── Self-registration gate (C-3 hardening) ───────────────────
    REGISTRATION_ENABLED: bool = False  # Default OFF — users must be provisioned by an admin

    # ── Database (Async — FastAPI) ───────────────────────────────
    DATABASE_ASYNC_URL: str = "postgresql+asyncpg://noc_admin:noc_secure_pass_2026@db:5432/noc_platform"

    # ── Database (Sync — Celery, CLI, Alembic) ───────────────────
    DATABASE_SYNC_URL: str = "postgresql://noc_admin:noc_secure_pass_2026@db:5432/noc_platform"

    # ── Redis Broker (Celery queues — noeviction) ────────────────
    CELERY_BROKER_URL: str = "redis://redis-broker:6379/0"

    # ── Redis Cache (App data, WebSockets — LRU eviction) ────────
    CACHE_REDIS_URL: str = "redis://redis-cache:6379/0"

    # ── Redis Lock Store (noeviction, falls back to CELERY_BROKER_URL) ─
    LOCK_REDIS_URL: str = ""

    # ── JWT Authentication ───────────────────────────────────────
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    JWT_REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # ── LibreNMS Integration ─────────────────────────────────────
    LIBRENMS_URL: str = ""
    LIBRENMS_TOKEN: str = ""
    ALERT_POLL_INTERVAL_SECONDS: int = 60
    DEVICE_SYNC_INTERVAL_SECONDS: int = 300

    # ── Incident Notifications (SMTP Email) ──────────────────────
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "noc@localhost"
    SMTP_USE_TLS: bool = True

    # ── Meta WhatsApp Cloud API (Graph API v20.0+) ───────────────
    WHATSAPP_CLOUD_ENABLED: bool = False
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_BUSINESS_ACCOUNT_ID: str = ""
    WHATSAPP_API_TOKEN: str = ""
    WHATSAPP_WEBHOOK_VERIFY_TOKEN: str = "noc_meta_verify_token_2026"
    WHATSAPP_APP_SECRET: str = ""
    WHATSAPP_TEMPLATE_NAME: str = "noc_incident_alert"
    WHATSAPP_TEMPLATE_LANG: str = "en"

    # ── Celery Worker Safety (Contract C4) ───────────────────────
    CELERY_VISIBILITY_TIMEOUT: int = 21600  # 6 hours
    DEVICE_LOCK_TTL_SECONDS: int = 3600     # 1 hour per-device lock

    # ── Phase 1 SSH & Credential Security ────────────────────────
    BULK_ASSIGN_MAX_DEVICES: int = 200
    SSH_VERIFY_HOST_KEYS: bool = True
    SSH_HOST_KEY_MODE: str = "enforce"  # "enforce" | "report_only"

    # ── Phase 4 Execution, Concurrency & Proxy Hardening ─────────
    CONFIG_CANARY_FIRST: bool = True
    CONFIG_MAX_PARALLEL_WORKERS: int = 3
    CONFIG_MAX_CONSECUTIVE_AUTH_FAILURES: int = 3
    CONFIG_JOB_TASK_TIME_LIMIT_SECONDS: int = 600
    SSH_DEFAULT_DELAY_FACTOR: float = 1.0
    SSH_LEGACY_DELAY_FACTOR: float = 1.5
    TRUSTED_PROXY_IPS: str = "127.0.0.1,::1,172.16.0.0/12,10.0.0.0/8,192.168.0.0/16"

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
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        """Parsed CORS allowed origins."""
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Cached settings singleton — loaded once at startup."""
    return Settings()

