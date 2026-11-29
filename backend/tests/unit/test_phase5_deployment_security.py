"""
Phase 5 Deployment, Configuration, and Hygiene Tests (M5, M6, Secrets, Docs Gate).
"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings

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


def test_p5_docker_compose_no_default_redis_or_flower_passwords():
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "noc_redis_secure_2026" not in compose
    assert "FLOWER_PASSWORD:-changeme" not in compose
    assert "REDIS_PASSWORD:?" in compose
    assert "FLOWER_PASSWORD:?" in compose


def test_p5_nginx_tls_and_static_security_headers():
    nginx = (REPO_ROOT / "frontend" / "nginx.conf").read_text(encoding="utf-8")
    assert "listen 443 ssl;" in nginx
    assert "return 301 https://$host$request_uri;" in nginx
    assert "Strict-Transport-Security" in nginx
    static_block = nginx.split("location ~* \\.(js|css")[1]
    assert "X-Frame-Options" in static_block
    assert "Content-Security-Policy" in static_block
