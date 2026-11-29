"""
Phase 3 Command Guardrails (N5) and Surgical Rollback Safety (N4) Tests.
Covers all Phase 3 completion items 1-6.
"""

from unittest.mock import MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_current_user, get_db
from app.api.v1.config_jobs import _build_rollback_commands, _strip_volatile_lines
from app.core.database import Base
from app.core.encryption import encrypt_value
from app.core.security import hash_password
from app.main import app
from app.models.audit import AuditLog
from app.models.config_job import ConfigBackup, ConfigJob, ConfigResult
from app.models.device import Credential, Device
from app.models.user import User, UserRole
from app.services.command_guardrails import find_risky_commands, validate_commands
from app.services.netmiko_driver import NetmikoDriver
from app.services.template_engine import TemplateEngine
from app.tasks.config_tasks import _record_device_result


@pytest.mark.parametrize(
    "bad_cmd",
    [
        "reload",
        "REL",
        "do reload",
        "do\t  write erase",
        "wr er",
        "WRITE ERASE",
        "erase startup-config",
        "erase flash:vlan.dat",
        "reset saved-configuration",
        "format flash:",
        "delete /force flash:vlan.dat",
        "delete /unreserved flash:vrpcfg.zip",
        "request system zeroize",
        "crypto key zeroize rsa",
        "copy tftp: startup-config",
        "configure replace flash:old.cfg",
        "boot system flash:image.bin",
        "tclsh",
        "vlan 10; reload",
        "vlan 10 && write erase",
        "description `whoami`",
        "description $(id)",
        "description bad\x00cmd",
    ],
)
def test_p3_6_guardrails_blocks_start_and_do_and_abbreviations(bad_cmd):
    with pytest.raises(ValueError, match="Command guardrail blocked"):
        validate_commands(bad_cmd)


def test_p3_6_guardrails_allows_safe_substrings_and_detects_risky_commands():
    # Substrings in descriptions must be allowed
    allowed = validate_commands([
        "interface GigabitEthernet0/1",
        " description reboot-schedule",
        " description bash-server",
    ])
    assert len(allowed) == 3

    risky = find_risky_commands([
        "username backdoor privilege 15 secret P@ss",
        "snmp-server community private RW",
        "no aaa new-model",
        "no ip ssh",
        "line vty 0 4",
    ])
    assert len(risky) == 5


def test_p3_5_junos_refused_with_clear_unsupported_error():
    driver = NetmikoDriver()
    dev = Device(id=888, hostname="junos-1", ip_address="192.0.2.88", vendor="juniper_junos")
    with (
        patch("app.services.netmiko_driver.sync_acquire_device_lock", return_value=True),
        patch("app.services.netmiko_driver.sync_release_device_lock"),
        patch("app.services.netmiko_driver.ConnectHandler") as mock_conn,
    ):
        res = driver.push_configuration(dev, ["set system host-name r1"])
        assert res["status"] == "failed"
        assert "unsupported" in res["error"].lower()
        mock_conn.assert_not_called()


def test_p3_2_post_change_snapshot_captured_and_drift_ignores_volatile():
    driver = NetmikoDriver()
    dev = Device(
        id=889,
        hostname="sw-post",
        ip_address="192.0.2.89",
        vendor="cisco_ios",
        ssh_host_key_status="approved",
        ssh_host_key_fingerprint="SHA256:ok",
    )
    cred = Credential(name="c1", username="noc", encrypted_password=encrypt_value("Pass123!"))
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.send_command.side_effect = ["! pre\nhostname sw-post", "! post\nhostname sw-post\nvlan 10"]
    conn.send_config_set.return_value = "vlan 10"
    conn.save_config.return_value = "[OK]"

    with (
        patch("app.services.netmiko_driver.sync_acquire_device_lock", return_value=True),
        patch("app.services.netmiko_driver.sync_release_device_lock"),
        patch("app.services.netmiko_driver.NetmikoDriver._open_pinned_connection", return_value=(conn, None)),
    ):
        res = driver.push_configuration(dev, ["vlan 10"], credential=cred)
        assert res["status"] == "success"
        assert "vlan 10" in res["post_change_backup"]

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    with SessionClass() as db:
        job = ConfigJob(job_id="j-post", raw_commands="vlan 10", status="running", total_devices=1)
        db.add(job)
        db.flush()
        _record_device_result(db, job, dev.id, "vlan 10", res)
        bks = db.execute(select(ConfigBackup).where(ConfigBackup.job_id == job.id)).scalars().all()
        assert {b.backup_type for b in bks} == {"pre_change", "post_change"}
    Base.metadata.drop_all(engine)

    assert _strip_volatile_lines("! Last configuration change at 10:00\nhostname sw1") == _strip_volatile_lines(
        "! Last configuration change at 12:00\nhostname sw1"
    )


def test_p3_3_no_shutdown_preserved_and_ios_vlan_requires_show_vlan_brief():
    # Never turn no shutdown / undo shutdown into shutdown
    cmds, skipped = _build_rollback_commands(
        "hostname sw1\ninterface Gi0/1\n description Old\n",
        "cisco_ios",
        "interface Gi0/1\n description Uplink\n no shutdown\nexit",
    )
    assert "shutdown" not in cmds.lower()
    assert any("no shutdown" in s["line"] for s in skipped)

    # IOS VLAN without show vlan brief -> skipped & warned
    cmds2, skipped2 = _build_rollback_commands(
        "hostname sw1\n",
        "cisco_ios",
        "vlan 250\n name GUEST\nexit\nntp server 1.1.1.1",
    )
    assert "no vlan 250" not in cmds2
    assert any("vlan 250" in s["line"] for s in skipped2)

    # IOS VLAN with show vlan brief proving VLAN 250 did not exist -> negated
    cmds3, skipped3 = _build_rollback_commands(
        "hostname sw1\nshow vlan brief\n1 default active\n",
        "cisco_ios",
        "vlan 250\n name GUEST\nexit",
    )
    assert "no vlan 250" in cmds3
    assert skipped3 == []


def test_p3_template_engine_blocks_ssti_and_guardrail_output():
    engine = TemplateEngine()
    with pytest.raises(Exception):
        engine.render("{{ ''.__class__.__mro__[1].__subclasses__() }}", {})
    with pytest.raises(ValueError, match="Command guardrail blocked"):
        engine.render("vlan {{ id }}\nreload", {"id": 100})


@pytest.mark.asyncio
async def test_p3_1_4_6_rollback_admin_only_preview_hash_drift_and_risky_commands(test_async_session):
    admin = User(email="adm_p3@noc.local", hashed_password=hash_password("Pass123!"), full_name="Adm", role=UserRole.ADMIN)
    eng = User(email="eng_p3@noc.local", hashed_password=hash_password("Pass123!"), full_name="Eng", role=UserRole.ENGINEER)
    viewer = User(email="view_p3@noc.local", hashed_password=hash_password("Pass123!"), full_name="View", role=UserRole.VIEWER)
    dev = Device(hostname="sw-p3", ip_address="192.168.33.10", vendor="cisco_ios", review_state="approved")
    test_async_session.add_all([admin, eng, viewer, dev])
    await test_async_session.flush()

    # Job 1 + backup linked via ConfigResult.backup_id
    job = ConfigJob(job_id="orig-p3-job", raw_commands="ntp server 1.1.1.1", status="completed", total_devices=1)
    test_async_session.add(job)
    await test_async_session.flush()
    bk = ConfigBackup(device_id=dev.id, config_text="hostname sw-p3\n", backup_type="pre_change", job_id=job.id)
    test_async_session.add(bk)
    await test_async_session.flush()
    test_async_session.add(
        ConfigResult(
            job_id=job.id,
            device_id=dev.id,
            status="success",
            rendered_config="ntp server 1.1.1.1\nusername backdoor privilege 15 secret x",
            backup_id=bk.id,
        )
    )
    # Post-change snapshot + newer drifted snapshot
    test_async_session.add(ConfigBackup(device_id=dev.id, config_text="hostname sw-p3\nntp server 1.1.1.1", backup_type="post_change", job_id=job.id))
    test_async_session.add(ConfigBackup(device_id=dev.id, config_text="hostname sw-p3\nntp server 8.8.8.8", backup_type="manual_baseline"))

    # Rollback job backup (must refuse rollback-of-rollback)
    rb_job = ConfigJob(job_id="rb-orig", raw_commands="no ntp server 1.1.1.1", variables={"_is_rollback": True}, status="completed", total_devices=1)
    test_async_session.add(rb_job)
    await test_async_session.flush()
    bk_rb = ConfigBackup(device_id=dev.id, config_text="hostname sw-p3\n", backup_type="pre_change", job_id=rb_job.id)
    test_async_session.add(bk_rb)
    await test_async_session.flush()
    test_async_session.add(ConfigResult(job_id=rb_job.id, device_id=dev.id, status="success", rendered_config="no ntp server 1.1.1.1", backup_id=bk_rb.id))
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
            # Engineer & Viewer get 403 on rollback
            assert (await client.post(f"/api/v1/config-jobs/backups/{bk.id}/rollback")).status_code == 403
            current_actor["user"] = viewer
            assert (await client.post(f"/api/v1/config-jobs/backups/{bk.id}/rollback")).status_code == 403

            # Risky command as engineer -> 403
            current_actor["user"] = eng
            r_risky_eng = await client.post(
                "/api/v1/config-jobs",
                json={"device_ids": [dev.id], "raw_commands": "snmp-server community pub RW"},
            )
            assert r_risky_eng.status_code == 403

            # Admin: risky command without confirm_risky -> 422; with confirm_risky=true -> 202 + audited
            current_actor["user"] = admin
            r_risky_no = await client.post(
                "/api/v1/config-jobs",
                json={"device_ids": [dev.id], "raw_commands": "snmp-server community pub RW"},
            )
            assert r_risky_no.status_code == 422
            with patch("app.api.v1.config_jobs.execute_config_job_task.delay"):
                r_risky_ok = await client.post(
                    "/api/v1/config-jobs",
                    json={"device_ids": [dev.id], "raw_commands": "snmp-server community pub RW", "confirm_risky": True},
                )
            assert r_risky_ok.status_code == 202

            # Rollback of a rollback job -> 422
            assert (await client.post(f"/api/v1/config-jobs/backups/{bk_rb.id}/rollback")).status_code == 422

            # Rollback preview -> returns commands, diff, drift_warning, skipped_lines, preview_hash
            r_prev = await client.post(f"/api/v1/config-jobs/backups/{bk.id}/rollback", json={"confirm": False})
            assert r_prev.status_code == 202
            pdata = r_prev.json()
            assert pdata["mode"] == "preview"
            assert "no ntp server 1.1.1.1" in pdata["commands"]
            assert pdata["drift_warning"] is not None
            assert any("username" in s["line"] for s in pdata["skipped_lines"])
            assert pdata["preview_hash"]

            # Confirm with wrong hash -> 422
            r_bad_hash = await client.post(
                f"/api/v1/config-jobs/backups/{bk.id}/rollback",
                json={"confirm": True, "preview_hash": "wrong"},
            )
            assert r_bad_hash.status_code == 422

            # Confirm with valid hash -> 202 executed
            with patch("app.api.v1.config_jobs.execute_config_job_task.delay"):
                r_exec = await client.post(
                    f"/api/v1/config-jobs/backups/{bk.id}/rollback",
                    json={"confirm": True, "preview_hash": pdata["preview_hash"]},
                )
            assert r_exec.status_code == 202
            assert r_exec.json()["mode"] == "executed"
            assert r_exec.json()["rollback_job_id"]

        risky_logs = (await test_async_session.execute(
            select(AuditLog).where(AuditLog.action == "config_job.risky_command")
        )).scalars().all()
        assert {entry.outcome for entry in risky_logs} == {"denied", "success"}
    finally:
        app.dependency_overrides.clear()



def test_p3_huawei_undo_port_link_type_rollback_syntax():
    cmds, _ = _build_rollback_commands(
        "sysname SW1\ninterface XGigabitEthernet0/0/4\n",
        "huawei_vrp",
        "interface XGigabitEthernet0/0/4\n port link-type trunk\n port trunk allow-pass vlan 143\n quit",
    )
    lines = [ln.strip() for ln in cmds.splitlines()]
    assert "undo port link-type" in lines
    assert "undo port link-type trunk" not in lines
    assert lines.index("undo port trunk allow-pass vlan 143") < lines.index("undo port link-type")



def test_p3_huawei_rollback_does_not_replay_unchanged_vlan_name():
    backup = "sysname SW1\nvlan 143\n name DATA_VLAN\n description DATA_VLAN\ninterface XGigabitEthernet0/0/4\n"
    pushed = "vlan 143\n description DATA_VLAN\n quit\ninterface XGigabitEthernet0/0/4\n port link-type trunk\n port trunk allow-pass vlan 143\n quit"
    cmds, _ = _build_rollback_commands(backup, "huawei_vrp", pushed)
    assert "name DATA_VLAN" not in cmds
    assert "undo port trunk allow-pass vlan 143" in cmds
    assert "undo port link-type" in cmds
