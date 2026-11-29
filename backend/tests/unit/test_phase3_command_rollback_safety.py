"""
Phase 3 Command Guardrails (N5) and Surgical Rollback Safety (N4) Tests.
"""

from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.api.deps import get_current_user, get_db
from app.api.v1.config_jobs import _build_rollback_commands
from app.core.security import hash_password
from app.main import app
from app.models.audit import AuditLog
from app.models.config_job import ConfigBackup, ConfigJob, ConfigResult
from app.models.device import Device
from app.models.user import User, UserRole
from app.services.command_guardrails import validate_commands
from app.services.netmiko_driver import NetmikoDriver
from app.services.template_engine import TemplateEngine


@pytest.mark.parametrize(
    "bad_cmd",
    [
        "reload",
        "reboot",
        "write erase",
        "erase startup-config",
        "reset saved-configuration",
        "format flash:",
        "delete /force flash:vlan.dat",
        "request system zeroize",
        "crypto key zeroize rsa",
        "tclsh",
        "vlan 10; reload",
        "vlan 10 && write erase",
        "description `whoami`",
        "description $(id)",
        "description bad\x00cmd",
    ],
)
def test_n5_command_guardrails_rejects_destructive_and_shell_escapes(bad_cmd):
    with pytest.raises(ValueError, match="Command guardrail blocked"):
        validate_commands(bad_cmd)


def test_n5_template_engine_blocks_ssti_and_guardrail_output():
    engine = TemplateEngine()
    with pytest.raises(Exception):
        engine.render("{{ ''.__class__.__mro__[1].__subclasses__() }}", {})

    with pytest.raises(ValueError, match="Command guardrail blocked"):
        engine.render("vlan {{ id }}\nreload", {"id": 100})

    safe = engine.render("vlan {{ id }}\n name {{ name }}", {"id": 100, "name": "CORP"})
    assert "vlan 100" in safe


def test_n5_netmiko_driver_blocks_guardrail_commands_before_ssh():
    driver = NetmikoDriver()
    dev = Device(id=777, hostname="sw-guard", ip_address="192.0.2.77", vendor="cisco_ios")
    with (
        patch("app.services.netmiko_driver.sync_acquire_device_lock", return_value=True),
        patch("app.services.netmiko_driver.sync_release_device_lock"),
        patch("app.services.netmiko_driver.ConnectHandler") as mock_conn,
    ):
        res = driver.push_configuration(dev, ["vlan 10", "write erase"])
        assert res["status"] == "failed"
        assert "Command guardrail blocked" in res["error"]
        mock_conn.assert_not_called()


def test_n4_surgical_rollback_refuses_missing_pushed_config_and_skips_sensitive_lines():
    # Without pushed_config, must refuse rather than replaying full running-config
    with pytest.raises(ValueError, match="Cannot generate safe surgical rollback"):
        _build_rollback_commands("hostname sw1\nusername admin secret xyz\n", "cisco_ios", "")

    # Sensitive access lines are never negated; safe lines are surgically reversed
    backup = "hostname sw1\ninterface GigabitEthernet0/1\n description Uplink\n no shutdown\n"
    pushed = "interface GigabitEthernet0/1\n shutdown\nexit\nusername rogue secret bad\n"
    rb = _build_rollback_commands(backup, "cisco_ios", pushed)
    assert "no shutdown" in rb
    assert "no username" not in rb


@pytest.mark.asyncio
async def test_n5_n4_api_guardrail_422_audit_and_rollback_safety(test_async_session):
    eng = User(email="eng_p3@noc.local", hashed_password=hash_password("Pass123!"), full_name="Eng", role=UserRole.ENGINEER)
    viewer = User(email="view_p3@noc.local", hashed_password=hash_password("Pass123!"), full_name="View", role=UserRole.VIEWER)
    dev = Device(hostname="sw-p3", ip_address="192.168.33.10", vendor="cisco_ios", review_state="approved")
    test_async_session.add_all([eng, viewer, dev])
    await test_async_session.flush()

    # Backup without pushed_config -> rollback must fail 422
    bk_no_job = ConfigBackup(device_id=dev.id, config_text="hostname sw-p3\n", backup_type="manual_baseline")
    test_async_session.add(bk_no_job)
    await test_async_session.flush()

    # Backup with job + pushed_config -> rollback succeeds 202 and audits
    job = ConfigJob(job_id="orig-p3-job", raw_commands="vlan 250\nexit", status="completed", total_devices=1)
    test_async_session.add(job)
    await test_async_session.flush()
    test_async_session.add(ConfigResult(job_id=job.id, device_id=dev.id, status="success", rendered_config="vlan 250\nexit"))
    bk_with_job = ConfigBackup(device_id=dev.id, config_text="hostname sw-p3\n", backup_type="pre_change", job_id=job.id)
    test_async_session.add(bk_with_job)
    await test_async_session.commit()

    current_actor = {"user": eng}

    async def _override_db():
        yield test_async_session

    async def _override_user():
        return current_actor["user"]

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_user

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Destructive raw command -> 422 + audited
            r_bad = await client.post(
                "/api/v1/config-jobs",
                json={"device_ids": [dev.id], "raw_commands": "vlan 10\nwrite erase"},
            )
            assert r_bad.status_code == 422
            assert "Command guardrail blocked" in r_bad.text

            # Preview diff with destructive raw command -> 422
            r_prev = await client.post(
                "/api/v1/config-jobs/preview-diff",
                json={"device_id": dev.id, "raw_commands": "reload"},
            )
            assert r_prev.status_code == 422

            # Rollback on backup with no pushed_config -> 422
            r_rb_bad = await client.post(f"/api/v1/config-jobs/backups/{bk_no_job.id}/rollback")
            assert r_rb_bad.status_code == 422

            # Rollback on backup with pushed_config -> 202
            with patch("app.api.v1.config_jobs.execute_config_job_task.delay"):
                r_rb_ok = await client.post(f"/api/v1/config-jobs/backups/{bk_with_job.id}/rollback")
            assert r_rb_ok.status_code == 202

            # Viewer cannot rollback -> 403
            current_actor["user"] = viewer
            r_rb_view = await client.post(f"/api/v1/config-jobs/backups/{bk_with_job.id}/rollback")
            assert r_rb_view.status_code == 403

        blocked_logs = (await test_async_session.execute(
            select(AuditLog).where(AuditLog.action == "config_job.guardrail_blocked")
        )).scalars().all()
        assert len(blocked_logs) == 2
        assert all(entry.outcome == "denied" for entry in blocked_logs)
    finally:
        app.dependency_overrides.clear()
