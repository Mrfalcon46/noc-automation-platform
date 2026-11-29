"""
Phase 4 Security & Reliability Hardening Tests (H3, H4, M1, M2, M4, M8, M9, M10, N7, N8, N10, N12).
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_current_user, get_db
from app.core.database import Base
from app.core.encryption import decrypt_value, encrypt_value
from app.core.rate_limit import get_real_client_ip, is_rate_limited
from app.core.security import hash_password
from app.main import app
from app.models.audit import AuditLog
from app.models.config_job import ConfigBackup, ConfigJob, ConfigResult
from app.models.device import Credential, Device
from app.models.engineer import Engineer
from app.models.user import User, UserRole
from app.services.backup_redaction import redact_config_secrets
from app.services.netmiko_driver import NetmikoDriver
from app.tasks.config_tasks import execute_config_job_task


def test_p4_7_h4_pre_change_backup_failure_aborts_device_without_push():
    driver = NetmikoDriver()
    dev = Device(
        id=901,
        hostname="sw-h4",
        ip_address="192.0.2.91",
        vendor="cisco_ios",
        ssh_host_key_status="approved",
        ssh_host_key_fingerprint="SHA256:ok",
    )
    cred = Credential(name="c-h4", username="noc", encrypted_password=encrypt_value("Pass123!"))
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.send_command.side_effect = RuntimeError("timeout reading running-config")

    with (
        patch("app.services.netmiko_driver.sync_acquire_device_lock", return_value=True),
        patch("app.services.netmiko_driver.sync_release_device_lock"),
        patch("app.services.netmiko_driver.NetmikoDriver._open_pinned_connection", return_value=(conn, None)),
    ):
        res = driver.push_configuration(dev, ["vlan 10"], credential=cred)
        assert res["status"] == "failed"
        assert "Pre-change backup failed" in res["error"]
        assert res["pre_change_backup"] == ""
        conn.send_config_set.assert_not_called()


def test_p4_8_n7_worker_exception_isolated_and_recorded():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    with SessionClass() as db:
        cred = Credential(name="c-n7", username="noc", encrypted_password=encrypt_value("Pass123!"))
        db.add(cred)
        db.flush()
        d1 = Device(hostname="sw-n7-1", ip_address="192.0.2.11", vendor="cisco_ios", review_state="approved", credential_id=cred.id)
        d2 = Device(hostname="sw-n7-2", ip_address="192.0.2.12", vendor="cisco_ios", review_state="approved", credential_id=cred.id)
        db.add_all([d1, d2])
        db.flush()
        job = ConfigJob(job_id="job-n7", raw_commands="vlan 10", status="pending", total_devices=2)
        db.add(job)
        db.commit()

        def _side_effect(device, config_commands, credential=None):
            if device.id == d1.id:
                return {"status": "success", "output_log": "ok", "duration_ms": 5, "pre_change_backup": "hostname sw1", "error": None}
            raise RuntimeError("unexpected thread crash")

        with (
            patch("app.tasks.config_tasks.SessionLocal", SessionClass),
            patch("app.tasks.config_tasks.NetmikoDriver.push_configuration", side_effect=_side_effect),
        ):
            out = execute_config_job_task("job-n7", [d1.id, d2.id])
            assert out["status"] == "partially_failed"
            assert out["success_count"] == 1
            assert out["failed_count"] == 1
            results = db.execute(select(ConfigResult).where(ConfigResult.job_id == job.id)).scalars().all()
            assert len(results) == 2
    Base.metadata.drop_all(engine)


def test_p4_9_n8_canary_first_and_consecutive_auth_circuit_breaker():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    with SessionClass() as db:
        cred = Credential(name="c-n8", username="noc", encrypted_password=encrypt_value("Pass123!"))
        db.add(cred)
        db.flush()
        devs = [
            Device(hostname=f"sw-n8-{i}", ip_address=f"192.0.2.{20+i}", vendor="cisco_ios", review_state="approved", credential_id=cred.id)
            for i in range(6)
        ]
        db.add_all(devs)
        db.flush()
        job = ConfigJob(job_id="job-n8", raw_commands="vlan 10", status="pending", total_devices=6)
        db.add(job)
        db.commit()

        # Canary succeeds, then next 3 auth failures trigger circuit breaker and skip remaining
        def _side_effect(device, config_commands, credential=None):
            if device.id == devs[0].id:
                return {"status": "success", "output_log": "ok", "duration_ms": 1, "pre_change_backup": "hostname sw0", "error": None}
            return {"status": "failed", "output_log": "", "duration_ms": 1, "pre_change_backup": "", "error": "SSH Authentication failed", "auth_failed": True}

        mock_settings = SimpleNamespace(
            CONFIG_CANARY_FIRST=True,
            CONFIG_MAX_PARALLEL_WORKERS=1,
            CONFIG_MAX_CONSECUTIVE_AUTH_FAILURES=3,
            CONFIG_JOB_TASK_TIME_LIMIT_SECONDS=600,
        )
        with (
            patch("app.tasks.config_tasks.SessionLocal", SessionClass),
            patch("app.tasks.config_tasks.get_settings", return_value=mock_settings),
            patch("app.tasks.config_tasks.NetmikoDriver.push_configuration", side_effect=_side_effect),
        ):
            execute_config_job_task("job-n8", [d.id for d in devs])
            results = db.execute(select(ConfigResult).where(ConfigResult.job_id == job.id)).scalars().all()
            statuses = [r.status for r in results]
            assert "skipped" in statuses
    Base.metadata.drop_all(engine)


def test_p4_10_n10_per_vendor_ssh_delay_setting():
    cred = Credential(name="c-n10", username="noc", encrypted_password=encrypt_value("Pass123!"))
    cisco = Device(hostname="c1", ip_address="192.0.2.30", vendor="cisco_ios")
    huawei = Device(hostname="h1", ip_address="192.0.2.31", vendor="huawei_vrp")
    p_cisco = NetmikoDriver.build_connection_params(cisco, cred)
    p_huawei = NetmikoDriver.build_connection_params(huawei, cred)
    assert p_cisco["global_delay_factor"] == 1.0
    assert p_huawei["global_delay_factor"] == 1.5


@pytest.mark.asyncio
async def test_p4_11_n12_preflight_endpoint_statuses_and_test_login(test_async_session):
    eng = User(email="eng_pf@noc.local", hashed_password=hash_password("Pass123!"), full_name="Eng", role=UserRole.ENGINEER)
    cred = Credential(name="pf-cred", username="noc", encrypted_password=encrypt_value("Pass123!"))
    test_async_session.add_all([eng, cred])
    await test_async_session.flush()

    d_ready = Device(hostname="sw-ready", ip_address="192.0.2.40", vendor="cisco_ios", review_state="approved", credential_id=cred.id, ssh_host_key_status="approved", ssh_host_key_fingerprint="SHA256:x")
    d_missing = Device(hostname="sw-nocred", ip_address="192.0.2.41", vendor="cisco_ios", review_state="approved", ssh_host_key_status="approved", ssh_host_key_fingerprint="SHA256:x")
    d_hk = Device(hostname="sw-nohk", ip_address="192.0.2.42", vendor="cisco_ios", review_state="approved", credential_id=cred.id, ssh_host_key_status="unverified")
    d_rev = Device(hostname="sw-rev", ip_address="192.0.2.43", vendor="cisco_ios", review_state="needs_review", credential_id=cred.id)
    d_junos = Device(hostname="sw-jun", ip_address="192.0.2.44", vendor="juniper_junos", review_state="approved", credential_id=cred.id)
    test_async_session.add_all([d_ready, d_missing, d_hk, d_rev, d_junos])
    await test_async_session.commit()

    async def _override_db():
        yield test_async_session

    async def _override_user():
        return eng

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            with patch("app.api.v1.config_jobs.is_device_locked", AsyncMock(return_value=False)):
                r = await client.post(
                    "/api/v1/config-jobs/preflight",
                    json={"device_ids": [d_ready.id, d_missing.id, d_hk.id, d_rev.id, d_junos.id]},
                )
            assert r.status_code == 200
            data = r.json()
            assert data["all_ready"] is False
            by_id = {item["device_id"]: item["status"] for item in data["devices"]}
            assert by_id[d_ready.id] == "ready"
            assert by_id[d_missing.id] == "missing_credential"
            assert by_id[d_hk.id] == "host_key_unapproved"
            assert by_id[d_rev.id] == "needs_review"
            assert by_id[d_junos.id] == "vendor_unsupported"

            with (
                patch("app.api.v1.config_jobs.is_device_locked", AsyncMock(return_value=False)),
                patch("app.api.v1.config_jobs.NetmikoDriver.test_login", return_value=(True, None)),
            ):
                r_login = await client.post(
                    "/api/v1/config-jobs/preflight",
                    json={"device_ids": [d_ready.id], "test_login": True},
                )
            assert r_login.status_code == 200
            assert r_login.json()["all_ready"] is True
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_p4_14_h3_viewer_redaction_and_backup_secret_redaction_with_encrypted_raw(test_async_session):
    raw_cfg = (
        "hostname sw-h3\n"
        "snmp-server community SuperSecretRW RW\n"
        "tacacs-server key 7 0123456789\n"
        "enable secret 5 $1$abc$def\n"
    )
    redacted = redact_config_secrets(raw_cfg)
    assert "SuperSecretRW" not in redacted
    assert "0123456789" not in redacted
    assert "$1$abc$def" not in redacted
    assert "[REDACTED]" in redacted
    enc = encrypt_value(raw_cfg)
    assert "SuperSecretRW" in decrypt_value(enc)

    viewer = User(email="view_h3@noc.local", hashed_password=hash_password("Pass123!"), full_name="View", role=UserRole.VIEWER)
    dev = Device(hostname="sw-h3", ip_address="192.0.2.50", vendor="cisco_ios")
    test_async_session.add_all([viewer, dev])
    await test_async_session.flush()
    bk = ConfigBackup(device_id=dev.id, config_text=redacted, raw_config_encrypted=enc, backup_type="pre_change")
    job = ConfigJob(job_id="job-h3", raw_commands="vlan 10", status="completed", total_devices=1, success_count=1)
    test_async_session.add_all([bk, job])
    await test_async_session.flush()
    test_async_session.add(ConfigResult(job_id=job.id, device_id=dev.id, status="success", rendered_config="vlan 10", output_log="secret log"))
    await test_async_session.commit()

    async def _override_db():
        yield test_async_session

    async def _override_user():
        return viewer

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.get(f"/api/v1/config-jobs/backups/{bk.id}")).status_code == 403
            assert (await client.get(f"/api/v1/config-jobs/devices/{dev.id}/backups")).status_code == 403
            assert (await client.post("/api/v1/config-jobs/preview-diff", json={"device_id": dev.id, "raw_commands": "vlan 10"})).status_code == 403
            r_job = await client.get(f"/api/v1/config-jobs/{job.job_id}")
            assert r_job.status_code == 200
            jdata = r_job.json()
            assert jdata["success_count"] == 1
            assert jdata["results"][0]["rendered_config"] is None
            assert jdata["results"][0]["output_log"] is None
    finally:
        app.dependency_overrides.clear()


def test_p4_16_m2_idempotent_redelivery_skips_already_succeeded_devices():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    SessionClass = sessionmaker(bind=engine)
    with SessionClass() as db:
        cred = Credential(name="c-m2", username="noc", encrypted_password=encrypt_value("Pass123!"))
        db.add(cred)
        db.flush()
        d1 = Device(hostname="sw-m2-1", ip_address="192.0.2.60", vendor="cisco_ios", review_state="approved", credential_id=cred.id)
        db.add(d1)
        db.flush()
        job = ConfigJob(job_id="job-m2", raw_commands="vlan 10", status="running", total_devices=1, success_count=1, failed_count=0)
        db.add(job)
        db.flush()
        db.add(ConfigResult(job_id=job.id, device_id=d1.id, status="success", rendered_config="vlan 10"))
        db.commit()

        with (
            patch("app.tasks.config_tasks.SessionLocal", SessionClass),
            patch("app.tasks.config_tasks.NetmikoDriver.push_configuration") as mock_push,
        ):
            out = execute_config_job_task("job-m2", [d1.id])
            mock_push.assert_not_called()
            assert out["success_count"] == 1
            assert out["status"] == "completed"
    Base.metadata.drop_all(engine)


@pytest.mark.asyncio
async def test_p4_17_18_m4_m8_credential_delete_409_and_engineer_self_update(test_async_session):
    admin = User(email="adm_p4@noc.local", hashed_password=hash_password("Pass123!"), full_name="Adm", role=UserRole.ADMIN)
    eng1 = User(email="eng1@noc.local", hashed_password=hash_password("Pass123!"), full_name="Eng1", role=UserRole.ENGINEER)
    eng2 = User(email="eng2@noc.local", hashed_password=hash_password("Pass123!"), full_name="Eng2", role=UserRole.ENGINEER)
    e1_row = Engineer(name="Eng1", email="eng1@noc.local", phone="+1000", is_active=True)
    e2_row = Engineer(name="Eng2", email="eng2@noc.local", phone="+2000", is_active=True)
    cred = Credential(name="ref-cred", username="noc", encrypted_password=encrypt_value("Pass123!"))
    test_async_session.add_all([admin, eng1, eng2, e1_row, e2_row, cred])
    await test_async_session.flush()
    dev = Device(hostname="sw-m4", ip_address="192.0.2.70", vendor="cisco_ios", credential_id=cred.id)
    test_async_session.add(dev)
    await test_async_session.commit()

    current_actor = {"user": eng1}

    async def _override_db():
        yield test_async_session

    async def _override_user():
        return current_actor["user"]

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_user
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # M8: eng1 cannot update eng2 (403), but CAN update own record (200)
            assert (await client.put(f"/api/v1/engineers/{e2_row.id}", json={"phone": "+9999"})).status_code == 403
            assert (await client.put(f"/api/v1/engineers/{e1_row.id}", json={"phone": "+1111"})).status_code == 200

            # M4: deleting referenced credential without force -> 409; with force=true -> 204 + audited
            current_actor["user"] = admin
            r_409 = await client.delete(f"/api/v1/credentials/{cred.id}")
            assert r_409.status_code == 409
            assert "1 device(s)" in r_409.text

            r_204 = await client.delete(f"/api/v1/credentials/{cred.id}?force=true")
            assert r_204.status_code == 204
            await test_async_session.refresh(dev)
            assert dev.credential_id is None

        logs = (await test_async_session.execute(select(AuditLog).where(AuditLog.action == "credential.delete"))).scalars().all()
        assert len(logs) == 1
    finally:
        app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_p4_19_20_m9_m10_proxy_ip_rate_limit_fail_open_and_login_case(caplog):
    req = MagicMock()
    req.client = SimpleNamespace(host="127.0.0.1")
    req.headers = {"x-forwarded-for": "203.0.113.5, 127.0.0.1"}
    assert get_real_client_ip(req) == "203.0.113.5"

    with patch("app.core.rate_limit.redis_cache.incr", side_effect=RuntimeError("redis down")):
        with caplog.at_level("WARNING"):
            limited = await is_rate_limited("login_ip:203.0.113.5", limit=5)
        assert limited is False
        assert "failing open" in caplog.text.lower()
