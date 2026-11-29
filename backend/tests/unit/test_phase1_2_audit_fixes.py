"""
Targeted tests for the Phase 1+2 security audit fixes (items 1-8).
"""

import ipaddress
import socket
import threading
import time
from unittest.mock import MagicMock, patch

import paramiko
import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_current_user, get_db
from app.core.database import Base
from app.core.encryption import encrypt_value
from app.core.json_utils import safe_json_loads
from app.core.security import hash_password
from app.main import app
from app.models.audit import AuditLog
from app.models.device import Credential, Device
from app.models.user import User, UserRole
from app.schemas.config_job import validate_guided_params
from app.services.audit_service import sanitize_audit_details
from app.services.device_sync import DeviceSyncService
from app.services.netmiko_driver import (
    NetmikoDriver,
    compute_ssh_fingerprint,
    scan_ssh_host_key,
)
from app.services.template_engine import TemplateEngine, render_guided_commands
from app.tasks.config_tasks import execute_config_job_task


def test_1_host_key_pinning_enforced_on_same_connection():
    """
    1. Host key pinning must be enforced on the SAME connection that authenticates.
    Simulate first connection enrolling key1, then second connection presenting key2:
    PinnedHostKeyPolicy must raise before authentication and push_configuration must fail.
    """
    key1 = paramiko.RSAKey.generate(2048)
    key2 = paramiko.RSAKey.generate(2048)
    fp1 = compute_ssh_fingerprint(key1)

    dev = Device(
        id=501,
        hostname="sw-pin-test",
        ip_address="192.168.99.10",
        vendor="cisco_ios",
        ssh_host_key_status="approved",
        ssh_host_key_type=key1.get_name(),
        ssh_host_key_fingerprint=fp1,
    )
    cred = Credential(name="pin-cred", username="noc", encrypted_password=encrypt_value("Secret123!"))
    driver = NetmikoDriver()

    # Connection 1: presents key1 (matches approved pin) -> succeeds
    conn1 = MagicMock()
    conn1.__enter__.return_value = conn1
    conn1.send_command.return_value = "hostname sw-pin-test"
    conn1.send_config_set.return_value = "vlan 10"
    conn1.save_config.return_value = "[OK]"

    def _open_ok():
        conn1.key_policy.missing_host_key(None, dev.ip_address, key1)

    conn1._open.side_effect = _open_ok

    with (
        patch("app.services.netmiko_driver.sync_acquire_device_lock", return_value=True),
        patch("app.services.netmiko_driver.sync_release_device_lock"),
        patch("app.services.netmiko_driver.ConnectHandler", return_value=conn1),
    ):
        res1 = driver.push_configuration(dev, ["vlan 10"], credential=cred)
        assert res1["status"] == "success"

    # Connection 2: server presents key2 (!= key1) -> rejected BEFORE send_config_set / auth
    conn2 = MagicMock()
    conn2.__enter__.return_value = conn2

    def _open_mitm():
        conn2.key_policy.missing_host_key(None, dev.ip_address, key2)

    conn2._open.side_effect = _open_mitm

    with (
        patch("app.services.netmiko_driver.sync_acquire_device_lock", return_value=True),
        patch("app.services.netmiko_driver.sync_release_device_lock"),
        patch("app.services.netmiko_driver.ConnectHandler", return_value=conn2),
    ):
        res2 = driver.push_configuration(dev, ["vlan 10"], credential=cred)
        assert res2["status"] == "failed"
        assert "mismatch" in res2["error"].lower()
        conn2.send_config_set.assert_not_called()
        conn2.send_command.assert_not_called()


def test_2_template_variables_recursive_validation():
    """2. Reject newline/control chars inside nested lists and dicts; allow only str/int/float/bool leaves."""
    engine = TemplateEngine()
    tmpl = "{% for v in items %}{{ v }}\n{% endfor %}"

    with pytest.raises(ValueError, match="control characters"):
        engine.render(tmpl, {"items": ["ok", "b\nreload"]})

    with pytest.raises(ValueError, match="control characters"):
        engine.render("{{ cfg.desc }}", {"cfg": {"desc": "ok\r\nerase"}})

    with pytest.raises(ValueError, match="unsupported type"):
        engine.render("{{ x }}", {"x": None})

    with pytest.raises(ValueError, match="Reserved template variable"):
        engine.render("{{ cfg }}", {"cfg": {"_hidden": "1"}})

    rendered = engine.render("{{ cfg.name }} {{ cfg.id }} {{ cfg.ratio }} {{ cfg.ok }}", {
        "cfg": {"name": "uplink", "id": 10, "ratio": 1.5, "ok": True},
    })
    assert "uplink 10 1.5 True" in rendered


def test_3_routes_short_prefix_and_bad_next_hop():
    """3. Require confirm_default_route for prefix < /8 and reject loopback/multicast/unspecified/broadcast next_hop."""
    for dest, mask in [(str(ipaddress.IPv4Address(0)), "128.0.0.0"), ("128.0.0.0", "128.0.0.0"), (str(ipaddress.IPv4Address(0)), "254.0.0.0")]:
        with pytest.raises(ValidationError):
            validate_guided_params(
                "route",
                {"destination": dest, "netmask": mask, "next_hop": "10.0.0.1", "confirm_default_route": False},
            )
        ok = validate_guided_params(
            "route",
            {"destination": dest, "netmask": mask, "next_hop": "10.0.0.1", "confirm_default_route": True},
        )
        assert ok.confirm_default_route is True

    for bad_nh in ["127.0.0.1", "224.0.0.1", str(ipaddress.IPv4Address(0)), "255.255.255.255"]:
        with pytest.raises(ValidationError):
            validate_guided_params(
                "route",
                {"destination": "10.20.0.0", "netmask": "255.255.0.0", "next_hop": bad_nh},
            )


def test_4_scan_ssh_host_key_timeout_on_silent_tcp_server_and_legacy_vendor():
    """4. scan_ssh_host_key times out cleanly when server accepts TCP and never replies, and applies legacy algos."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]

    accepted = []

    def _accept_silent():
        conn, _ = srv.accept()
        accepted.append(conn)
        time.sleep(2.5)
        conn.close()

    t = threading.Thread(target=_accept_silent, daemon=True)
    t.start()
    try:
        with pytest.raises((TimeoutError, OSError, paramiko.SSHException)):
            scan_ssh_host_key("127.0.0.1", port=port, vendor="huawei_vrp", timeout=1)
    finally:
        for c in accepted:
            try:
                c.close()
            except Exception:
                pass
        srv.close()

    mock_sock = MagicMock()
    mock_transport = MagicMock()
    mock_key = paramiko.RSAKey.generate(2048)
    mock_transport.get_remote_server_key.return_value = mock_key
    with (
        patch("app.services.netmiko_driver.socket.create_connection", return_value=mock_sock),
        patch("app.services.netmiko_driver.paramiko.Transport", return_value=mock_transport) as mock_tr_cls,
    ):
        kt, fp = scan_ssh_host_key("192.0.2.1", port=22, vendor="huawei_vrp", timeout=5)
        assert kt == mock_key.get_name()
        assert fp.startswith("SHA256:")
        _, kwargs = mock_tr_cls.call_args
        assert kwargs["disabled_algorithms"] is not None
        assert "rsa-sha2-256" in kwargs["disabled_algorithms"]["pubkeys"]


def test_5_device_sync_blocked_ip_change_preserves_host_key():
    """5. When sync blocks an IP change on a trusted device, keep ssh_host_key approval intact."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    with SessionClass() as db:
        dev = Device(
            hostname="sw-trusted",
            ip_address="192.168.10.10",
            vendor="cisco_ios",
            review_state="approved",
            ssh_host_key_status="approved",
            ssh_host_key_type="ssh-rsa",
            ssh_host_key_fingerprint="SHA256:pinned-key",
        )
        db.add(dev)
        db.commit()

        raw = [{"hostname": "sw-trusted", "ip": "192.168.10.99", "os": "ios", "status": 1}]
        mock_client = MagicMock()
        mock_client.sync_get_devices.return_value = raw
        DeviceSyncService(librenms_client=mock_client).sync_devices(db)

        db.refresh(dev)
        assert dev.ip_address == "192.168.10.10"
        assert dev.review_state == "needs_review"
        assert dev.ssh_host_key_status == "approved"
        assert dev.ssh_host_key_fingerprint == "SHA256:pinned-key"
    Base.metadata.drop_all(engine)


def test_6_config_tasks_refuses_needs_review_and_enforces_allowed_vendors():
    """6. Worker refuses review_state='needs_review' and enforces Credential.allowed_vendors before SSH."""
    from app.models.config_job import ConfigJob, ConfigResult

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    with SessionClass() as db:
        cred_cisco = Credential(
            name="cisco-only",
            username="noc",
            encrypted_password=encrypt_value("Pass123!"),
            allowed_vendors=["cisco_ios"],
        )
        db.add(cred_cisco)
        db.flush()

        dev_review = Device(
            hostname="sw-needs-rev",
            ip_address="192.168.1.50",
            vendor="cisco_ios",
            review_state="needs_review",
            credential_id=cred_cisco.id,
        )
        dev_mismatch = Device(
            hostname="sw-junos",
            ip_address="192.168.1.51",
            vendor="juniper_junos",
            review_state="approved",
            credential_id=cred_cisco.id,
        )
        db.add_all([dev_review, dev_mismatch])
        db.flush()

        job = ConfigJob(
            job_id="job-audit-6",
            raw_commands="show version",
            status="pending",
            total_devices=2,
        )
        db.add(job)
        db.commit()

        with (
            patch("app.tasks.config_tasks.SessionLocal", SessionClass),
            patch("app.tasks.config_tasks.NetmikoDriver.push_configuration") as mock_push,
        ):
            execute_config_job_task("job-audit-6", [dev_review.id, dev_mismatch.id])
            mock_push.assert_not_called()

        results = db.execute(select(ConfigResult).where(ConfigResult.job_id == job.id)).scalars().all()
        errors_by_dev = {r.device_id: r.error_message for r in results}
        assert "needs_review" in errors_by_dev[dev_review.id]
        assert "not allowed for vendor" in errors_by_dev[dev_mismatch.id]
    Base.metadata.drop_all(engine)


@pytest.mark.asyncio
async def test_7_interface_check_requires_backup_or_admin_skip_with_audit(test_async_session):
    """7. When device has no backup, fail 422 unless ADMIN sets skip_interface_check=true (audited)."""
    admin = User(email="adm7@noc.local", hashed_password=hash_password("Pass123!"), full_name="Adm", role=UserRole.ADMIN)
    eng = User(email="eng7@noc.local", hashed_password=hash_password("Pass123!"), full_name="Eng", role=UserRole.ENGINEER)
    dev = Device(hostname="sw-nobk", ip_address="192.168.77.10", vendor="cisco_ios")
    test_async_session.add_all([admin, eng, dev])
    await test_async_session.commit()

    async def _override_db():
        yield test_async_session

    current_actor = {"user": eng}

    async def _override_user():
        return current_actor["user"]

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_user

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # No backup & skip_interface_check=False -> 422 (not silently skipped)
            r_no_bk = await client.post(
                "/api/v1/config-jobs",
                json={
                    "device_ids": [dev.id],
                    "guided_feature": "interface",
                    "guided_params": {"interface_name": "Gi0/1", "description": "Uplink", "admin_state": "no shutdown"},
                },
            )
            assert r_no_bk.status_code == 422
            assert "no configuration backup" in r_no_bk.text.lower()

            # Engineer trying skip_interface_check=True -> 403 + denied audit
            r_eng_skip = await client.post(
                "/api/v1/config-jobs",
                json={
                    "device_ids": [dev.id],
                    "guided_feature": "interface",
                    "guided_params": {"interface_name": "Gi0/1", "description": "Uplink", "admin_state": "no shutdown"},
                    "skip_interface_check": True,
                },
            )
            assert r_eng_skip.status_code == 403

            # Admin with skip_interface_check=True -> 202 + audited
            current_actor["user"] = admin
            with patch("app.api.v1.config_jobs.execute_config_job_task.delay"):
                r_adm_skip = await client.post(
                    "/api/v1/config-jobs",
                    json={
                        "device_ids": [dev.id],
                        "guided_feature": "interface",
                        "guided_params": {"interface_name": "Gi0/1", "description": "Uplink", "admin_state": "no shutdown"},
                        "skip_interface_check": True,
                    },
                )
            assert r_adm_skip.status_code == 202

        logs = (await test_async_session.execute(
            select(AuditLog).where(AuditLog.action == "config_job.skip_interface_check")
        )).scalars().all()
        outcomes = {entry.outcome for entry in logs}
        assert {"denied", "success"}.issubset(outcomes)
    finally:
        app.dependency_overrides.clear()


def test_8_low_items_extra_forbid_vlan_ranges_audit_sanitize_and_safe_json():
    """8. extra='forbid', allowed_vlans normalization + ranges, recursive audit sanitize, safe_json_loads."""
    with pytest.raises(ValidationError):
        validate_guided_params("vlan", {"vlan_id": 10, "name": "DATA", "unknown_field": "x"})

    vlan = validate_guided_params(
        "vlan",
        {"vlan_id": 10, "name": "DATA", "port": "Gi0/1", "mode": "trunk", "allowed_vlans": "10, 20, 30-40"},
    )
    assert vlan.allowed_vlans == "10,20,30-40"
    huawei_cmd = render_guided_commands(
        "huawei_vrp",
        "vlan",
        {"vlan_id": 10, "name": "DATA", "port": "GigabitEthernet0/0/1", "mode": "trunk", "allowed_vlans": "10, 20, 30-40"},
    )
    assert "30 to 40" in huawei_cmd

    with pytest.raises(ValidationError):
        validate_guided_params(
            "vlan",
            {"vlan_id": 10, "name": "DATA", "port": "Gi0/1", "mode": "trunk", "allowed_vlans": "40-30"},
        )

    cleaned = sanitize_audit_details({
        "ok": 1,
        "api_key": "k",
        "community": "public",
        "passphrase": "p",
        "authorization": "Bearer x",
        "items": [{"host": "sw1", "password": "secret", "community": "priv"}, {"host": "sw2"}],
    })
    assert set(cleaned.keys()) == {"ok", "items"}
    assert cleaned["items"] == [{"host": "sw1"}, {"host": "sw2"}]

    assert safe_json_loads("{bad-json", default=["fallback"]) == ["fallback"]
    assert safe_json_loads('["10.0.0.0/24"]', default=[]) == ["10.0.0.0/24"]
