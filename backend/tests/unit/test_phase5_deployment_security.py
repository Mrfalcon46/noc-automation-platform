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
