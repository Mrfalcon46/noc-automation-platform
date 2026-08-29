"""
Aggregate API Router — mounts all v1 endpoint modules.
"""

from fastapi import APIRouter

from app.api.v1.alerts import router as alerts_router
from app.api.v1.auth import router as auth_router
from app.api.v1.config_jobs import router as config_jobs_router
from app.api.v1.credentials import router as credentials_router
from app.api.v1.devices import router as devices_router
from app.api.v1.engineers import router as engineers_router
from app.api.v1.health import router as health_router
from app.api.v1.librenms import router as librenms_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.templates import router as templates_router
from app.api.v1.tickets import router as tickets_router

api_v1_router = APIRouter(prefix="/api/v1")

# ── Health Checks (no auth required) ─────────────────────────────
api_v1_router.include_router(health_router, prefix="/health", tags=["Health"])

# ── Authentication ───────────────────────────────────────────────
api_v1_router.include_router(auth_router, prefix="/auth", tags=["Authentication"])

# ── Alerts & Network Devices (Module 3) ──────────────────────────
api_v1_router.include_router(alerts_router, prefix="/alerts", tags=["Alerts"])
api_v1_router.include_router(devices_router, prefix="/devices", tags=["Devices"])

# ── LibreNMS Integration ─────────────────────────────────────────
api_v1_router.include_router(librenms_router, prefix="/librenms", tags=["LibreNMS"])

# ── Tickets & Engineers (Module 4) ───────────────────────────────
api_v1_router.include_router(tickets_router, prefix="/tickets", tags=["Tickets"])
api_v1_router.include_router(engineers_router, prefix="/engineers", tags=["Engineers"])

# ── Switch Config Automation & Templates (Module 5) ──────────────
api_v1_router.include_router(templates_router, prefix="/templates", tags=["Templates"])
api_v1_router.include_router(config_jobs_router, prefix="/config-jobs", tags=["Config Jobs"])

# ── Encrypted Credential Vault (Admin only — H-5) ────────────────
api_v1_router.include_router(credentials_router, prefix="/credentials", tags=["Credentials"])

# ── WhatsApp Notifications & Webhooks (Module 6) ─────────────────
api_v1_router.include_router(notifications_router, prefix="/notifications", tags=["Notifications"])

# Future routers will be added here in subsequent modules:
# api_v1_router.include_router(users_router, prefix="/users", tags=["Users"])
# api_v1_router.include_router(settings_router, prefix="/settings", tags=["Settings"])
# api_v1_router.include_router(devices_router, prefix="/devices", tags=["Devices"])
# api_v1_router.include_router(alerts_router, prefix="/alerts", tags=["Alerts"])
# api_v1_router.include_router(tickets_router, prefix="/tickets", tags=["Tickets"])
# api_v1_router.include_router(engineers_router, prefix="/engineers", tags=["Engineers"])
# api_v1_router.include_router(templates_router, prefix="/templates", tags=["Templates"])
# api_v1_router.include_router(config_jobs_router, prefix="/config-jobs", tags=["Config Jobs"])
# api_v1_router.include_router(credentials_router, prefix="/credentials", tags=["Credentials"])
# api_v1_router.include_router(notifications_router, prefix="/notifications", tags=["Notifications"])
# api_v1_router.include_router(dashboard_router, prefix="/dashboard", tags=["Dashboard"])
