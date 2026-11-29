"""
Phase 5 Deployment, Configuration, Hygiene, M1/M7/M9 Tests.
"""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.core.cache import derive_lock_redis_url
from app.core.database import Base
from app.core.rate_limit import get_real_client_ip, is_rate_limited
from app.models.device import Device
from app.services.device_sync import DeviceSyncService, _extract_device_fields, map_os_to_vendor

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_p5_insecure_ci_fernet_key_rejected():
    with pytest.raises(ValidationError):
        Settings(
            SECRET_KEY="a-very-strong-random-secret-key-for-testing-32-chars",
            ENCRYPTION_KEY="KRRA2zD1GJhh0rAQAbaRUFFVN-WEBckhsqk2lkJaynA=",
        )


def test_p5_docs_disabled_when_debug_false():
    from app.main import app, settings

    if not settings.DEBUG:
        assert app.docs_url is None
        assert app.openapi_url is None


def test_p5_gitignore_and_certs_and_compose_and_dockerfile():
    gi = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in (".env.*", "!.env.example", "certs/", "*.pem", "*.key", "*.crt", "*.p12", "*.pfx", "*.log"):
        assert pattern in gi

    cert_script = (REPO_ROOT / "scripts" / "generate_certs.sh").read_text(encoding="utf-8")
    assert "chmod 600" in cert_script
    assert "fullchain.pem" in cert_script
    assert "privkey.pem" in cert_script

    nginx = (REPO_ROOT / "frontend" / "nginx.conf").read_text(encoding="utf-8")
    assert "listen 443 ssl;" in nginx
    assert "fullchain.pem" in nginx
    assert "privkey.pem" in nginx
    assert "return 301 https://$host$request_uri;" in nginx
    assert "X-Forwarded-For $remote_addr" in nginx
    static_block = nginx.split("location ~* \\.(js|css")[1]
    assert "X-Frame-Options" in static_block
    assert "Content-Security-Policy" in static_block

    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "noc_redis_secure_2026" not in compose
    assert "FLOWER_PASSWORD:-changeme" not in compose
    assert "REDISCLI_AUTH" in compose
    assert " -a " not in compose
    assert "--proxy-headers" in compose

    dockerfile = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert "--require-hashes" in dockerfile
    assert "requirements.lock" in dockerfile

    start_noc = (REPO_ROOT / "start_noc.sh").read_text(encoding="utf-8")
    assert "generate_certs.sh" in start_noc
    assert "https://" in start_noc
    assert "docker compose exec -T backend alembic upgrade head" not in start_noc


def test_m1_lock_uses_noeviction_broker_db_1():
    url = derive_lock_redis_url("", "redis://:secret@redis-broker:6379/0")
    assert url == "redis://:secret@redis-broker:6379/1"


@pytest.mark.asyncio
async def test_m9_spoofed_x_forwarded_for_cannot_bypass_rate_limiter():
    # Untrusted external peer trying to spoof X-Forwarded-For must be keyed on its real peer IP
    req = MagicMock()
    req.client = SimpleNamespace(host="198.51.100.77")
    req.headers = {"x-forwarded-for": "1.2.3.4"}
    real_ip = get_real_client_ip(req)
    assert real_ip == "198.51.100.77"

    with patch("app.core.rate_limit.redis_cache.incr", new=AsyncMock(return_value=11)) as mock_incr:
        limited = await is_rate_limited(f"login_ip:{real_ip}", limit=10)
        assert limited is True
        mock_incr.assert_called_once_with("rl:login_ip:198.51.100.77")


def test_m7_sync_unknown_os_fqdn_and_vendor_protection():
    assert map_os_to_vendor(None) == "unknown"
    assert map_os_to_vendor("custom_vendor_xyz") == "unknown"

    extracted = _extract_device_fields({
        "hostname": "very-long-switch-hostname.core.datacenter.internal.example.com",
        "os": "unknown_os",
    })
    assert extracted["ip"] == ""
    assert extracted["vendor"] == "unknown"

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    with SessionClass() as db:
        dev = Device(
            hostname="sw-m7",
            ip_address="192.168.50.10",
            vendor="cisco_ios",
            review_state="approved",
            ssh_host_key_status="approved",
            ssh_host_key_fingerprint="SHA256:ok",
        )
        db.add(dev)
        db.commit()

        mock_client = MagicMock()
        mock_client.sync_get_devices.return_value = [
            {"hostname": "sw-m7", "ip": "192.168.50.10", "os": "vrp", "status": 1}
        ]
        DeviceSyncService(librenms_client=mock_client).sync_devices(db)
        db.refresh(dev)
        assert dev.vendor == "cisco_ios"
        assert dev.review_state == "needs_review"
    Base.metadata.drop_all(engine)



@pytest.mark.asyncio
async def test_get_device_ports_from_librenms_and_backup_fallback(test_async_session):
    from httpx import ASGITransport, AsyncClient

    from app.api.deps import get_current_user, get_db
    from app.core.security import hash_password
    from app.main import app
    from app.models.config_job import ConfigBackup
    from app.models.user import User, UserRole

    eng = User(email="eng_ports@noc.local", hashed_password=hash_password("Pass123!"), full_name="Eng", role=UserRole.ENGINEER)
    dev = Device(librenms_id=1, hostname="192.168.1.20", ip_address="192.168.1.20", vendor="huawei_vrp")
    test_async_session.add_all([eng, dev])
    await test_async_session.flush()
    test_async_session.add(
        ConfigBackup(
            device_id=dev.id,
            config_text="sysname sw1\ninterface GigabitEthernet0/0/1\ninterface GigabitEthernet0/0/18\n",
            backup_type="manual_baseline",
        )
    )
    await test_async_session.commit()

    async def _override_db():
        yield test_async_session

    async def _override_user():
        return eng

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_user

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            with (
                patch("app.api.v1.devices.LibreNMSClient.reload_credentials_async", new=AsyncMock()),
                patch(
                    "app.api.v1.devices.LibreNMSClient.get_device_ports",
                    new=AsyncMock(return_value=[
                        {"ifName": "GigabitEthernet0/0/1", "ifAlias": "Uplink", "ifOperStatus": "up"},
                        {"ifName": "NULL0", "ifAlias": "", "ifOperStatus": "up"},
                    ]),
                ),
            ):
                r1 = await client.get(f"/api/v1/devices/{dev.id}/ports")
            assert r1.status_code == 200
            assert r1.json() == [{"name": "GigabitEthernet0/0/1", "alias": "Uplink", "oper_status": "up", "admin_status": "", "source": "librenms"}]

            # Fallback to ConfigBackup when LibreNMS returns empty
            with (
                patch("app.api.v1.devices.LibreNMSClient.reload_credentials_async", new=AsyncMock()),
                patch("app.api.v1.devices.LibreNMSClient.get_device_ports", new=AsyncMock(return_value=[])),
            ):
                r2 = await client.get(f"/api/v1/devices/{dev.id}/ports")
            assert r2.status_code == 200
            assert [p["name"] for p in r2.json()] == ["GigabitEthernet0/0/1", "GigabitEthernet0/0/18"]
            assert all(p["source"] == "backup" for p in r2.json())
    finally:
        app.dependency_overrides.clear()
