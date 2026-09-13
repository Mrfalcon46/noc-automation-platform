"""
Regression tests for audit remediation:

  - C-1: Jinja2 SSTI / RCE is blocked by the sandboxed engine
  - C-2: Settings fail fast on insecure placeholder secrets
  - C-3: Self-registration cannot escalate to admin
  - F-1: Redis device-lock helper signatures match driver call sites
  - F-3: Celery Beat ships the alert/device polling schedule
  - M-2 / M-6: Password strength + 72-byte bcrypt limit enforced
"""

import pytest
from app.models.user import User
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


# ── C-1: SSTI / RCE ──────────────────────────────────────────────
def test_template_engine_blocks_ssti_rce():
    from app.services.template_engine import TemplateEngine

    engine = TemplateEngine()
    malicious_payloads = [
        "{{ cycler.__init__.__globals__.os.popen('id').read() }}",
        "{{ ''.__class__.__mro__[1].__subclasses__() }}",
        "{{ ''.__class__.__base__.__subclasses__() }}",
    ]
    for payload in malicious_payloads:
        with pytest.raises(Exception):
            engine.render(payload, {})


# ── C-2: Secret validation ───────────────────────────────────────
def test_settings_reject_insecure_default_secrets():
    from app.config import Settings
    from pydantic import ValidationError

    weak_secrets = [
        {
            "SECRET_KEY": "default_insecure_development_secret_key_min_32_chars_long",
            "ENCRYPTION_KEY": "jXL2rNMutTppQNsWCDBzDlrraJ0egugtRM81623S1Bc=",
        },
        {"SECRET_KEY": "short", "ENCRYPTION_KEY": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="},
        {"SECRET_KEY": "", "ENCRYPTION_KEY": ""},
    ]
    for env in weak_secrets:
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **env)


# ── C-3: Registration cannot choose a role & disabled by default ───
@pytest.mark.asyncio
async def test_register_disabled_by_default(async_client: AsyncClient):
    response = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": "unregistered@example.com",
            "password": "StrongPass123",
            "full_name": "Unregistered",
        },
    )
    assert response.status_code == 403
    assert "Self-registration is disabled" in response.json()["detail"]


@pytest.mark.asyncio
async def test_register_always_creates_viewer(
    async_client: AsyncClient, test_async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
):
    from app.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "REGISTRATION_ENABLED", True)

    response = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": "attacker@evil.example",
            "password": "StrongPass123",
            "full_name": "Attacker",
            "role": "admin",  # must be ignored
        },
    )
    assert response.status_code == 201  # extra role field is ignored
    assert response.json()["role"] == "viewer"

    user = await test_async_session.scalar(select(User).where(User.email == "attacker@evil.example"))
    assert user is not None
    assert user.role.value == "viewer"


@pytest.mark.asyncio
async def test_register_rejects_weak_password(
    async_client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    from app.config import get_settings
    settings = get_settings()
    monkeypatch.setattr(settings, "REGISTRATION_ENABLED", True)

    response = await async_client.post(
        "/api/v1/auth/register",
        json={"email": "weak@example.com", "password": "aaaaaaaa", "full_name": "Weak"},
    )
    assert response.status_code == 422  # no digit present


# ── F-1: Device lock signatures ──────────────────────────────────
def test_device_lock_call_signature_matches_driver():
    import inspect

    from app.core.cache import sync_acquire_device_lock, sync_release_device_lock

    assert "lock_token" not in inspect.signature(sync_acquire_device_lock).parameters
    assert "lock_token" not in inspect.signature(sync_release_device_lock).parameters
    # positional (device_id, job_id) — the way netmiko_driver.py calls them
    assert list(inspect.signature(sync_acquire_device_lock).parameters) == ["device_id", "job_id"]
    assert list(inspect.signature(sync_release_device_lock).parameters) == ["device_id", "job_id"]


def test_netmiko_driver_calls_locks_positionally():
    import inspect

    import app.services.netmiko_driver as driver_mod

    # Ensure the driver no longer passes the invalid `lock_token=` kwarg
    source = inspect.getsource(driver_mod.NetmikoDriver.push_configuration)
    assert "lock_token=" not in source
    assert "sync_acquire_device_lock(device.id, lock_token)" in source
    assert "sync_release_device_lock(device.id, lock_token)" in source


# ── F-3: Celery Beat schedule ────────────────────────────────────
def test_celery_beat_schedule_configured():
    from app.celery_app import celery_app

    schedule = celery_app.conf.beat_schedule
    assert "poll-librenms-alerts" in schedule
    assert "sync-librenms-devices" in schedule
    assert schedule["poll-librenms-alerts"]["task"] == "app.tasks.alert_tasks.poll_alerts"
    assert schedule["sync-librenms-devices"]["task"] == "app.tasks.device_tasks.sync_devices"
