"""
Phase 1 Security Hardening Tests (N1, N2, N9, H2).
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.api.deps import get_current_user, get_db
from app.core.encryption import encrypt_value
from app.core.security import hash_password
from app.main import app
from app.models.audit import AuditLog
from app.models.device import Device
from app.models.user import User, UserRole
from app.services.audit_service import sanitize_audit_details
from app.services.device_sync import DeviceSyncService
from app.services.netmiko_driver import NetmikoDriver


async def _make_client_for_user(db_session, role: UserRole, email: str) -> tuple[AsyncClient, User]:
    user = User(
        email=email,
        full_name=f"Test {role.value}",
        hashed_password=hash_password("TestPass123!"),
        role=role,
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    async def _override_db():
        yield db_session

    async def _override_user():
        return user

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_current_user] = _override_user
    client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
    return client, user


@pytest.mark.asyncio
async def test_n1a_rbac_and_reserved_variable_rejection(test_async_session):
    admin_client, admin = await _make_client_for_user(test_async_session, UserRole.ADMIN, "admin1@noc.local")
    async with admin_client:
        cred_res = await admin_client.post(
            "/api/v1/credentials",
            json={"name": "cred-1", "username": "noc", "password": "Secret123!"},
        )
        assert cred_res.status_code == 201
        cred_id = cred_res.json()["id"]

        dev_res = await admin_client.post(
            "/api/v1/devices",
            json={"hostname": "sw-1", "ip_address": "192.168.1.20", "vendor": "huawei_vrp", "credential_id": cred_id},
        )
        assert dev_res.status_code == 201
        dev_id = dev_res.json()["id"]

    eng_client, _ = await _make_client_for_user(test_async_session, UserRole.ENGINEER, "eng1@noc.local")
    async with eng_client:
        # Engineer cannot create device, change IP/cred, bulk assign, or use job credential_id
        r1 = await eng_client.post("/api/v1/devices", json={"hostname": "sw-2", "ip_address": "10.0.0.2", "vendor": "cisco_ios"})
        assert r1.status_code == 403

        r2 = await eng_client.put(f"/api/v1/devices/{dev_id}", json={"credential_id": cred_id})
        assert r2.status_code == 403

        r3 = await eng_client.put(f"/api/v1/devices/{dev_id}", json={"ip_address": "10.0.0.99"})
        assert r3.status_code == 403

        r4 = await eng_client.post("/api/v1/devices/bulk-assign-credential", json={"device_ids": [dev_id], "credential_id": cred_id})
        assert r4.status_code == 403

        r5 = await eng_client.post(
            "/api/v1/config-jobs",
            json={"device_ids": [dev_id], "raw_commands": "display version", "credential_id": cred_id},
        )
        assert r5.status_code == 403

        # Reserved '_' variable key rejected with 422
        r6 = await eng_client.post(
            "/api/v1/config-jobs",
            json={"device_ids": [dev_id], "raw_commands": "display version", "variables": {"_credential_id": cred_id}},
        )
        assert r6.status_code == 422

        r7 = await eng_client.post(
            "/api/v1/config-jobs/preview-diff",
            json={"device_id": dev_id, "raw_commands": "display version", "variables": {"_stop_on_failure": True}},
        )
        assert r7.status_code == 422

        # Engineer CAN submit normal config job using device's assigned credential
        with patch("app.api.v1.config_jobs.execute_config_job_task.delay"):
            r8 = await eng_client.post(
                "/api/v1/config-jobs",
                json={"device_ids": [dev_id], "raw_commands": "display version"},
            )
            assert r8.status_code == 202

    viewer_client, _ = await _make_client_for_user(test_async_session, UserRole.VIEWER, "viewer1@noc.local")
    async with viewer_client:
        rv1 = await viewer_client.get("/api/v1/credentials")
        assert rv1.status_code == 403
        rv2 = await viewer_client.get("/api/v1/credentials/default")
        assert rv2.status_code == 403
        rv3 = await viewer_client.get("/api/v1/audit-logs")
        assert rv3.status_code == 403

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_n1b_bulk_assign_dry_run_mismatch_clear_and_audit(test_async_session):
    admin_client, _ = await _make_client_for_user(test_async_session, UserRole.ADMIN, "admin2@noc.local")
    async with admin_client:
        c1 = (await admin_client.post(
            "/api/v1/credentials",
            json={"name": "huawei-only", "username": "hw", "password": "Pw1", "allowed_vendors": ["huawei_vrp"]},
        )).json()["id"]
        d1 = (await admin_client.post(
            "/api/v1/devices",
            json={"hostname": "hw-1", "ip_address": "192.168.1.20", "vendor": "huawei_vrp"},
        )).json()["id"]
        d2 = (await admin_client.post(
            "/api/v1/devices",
            json={"hostname": "cs-1", "ip_address": "192.168.1.21", "vendor": "cisco_ios"},
        )).json()["id"]

        # Dry run does not mutate DB
        dry = await admin_client.post(
            "/api/v1/devices/bulk-assign-credential",
            json={"device_ids": [d1, d2], "credential_id": c1, "dry_run": True},
        )
        assert dry.status_code == 200
        assert dry.json()["dry_run"] is True
        assert dry.json()["count"] == 2
        assert dry.json()["vendor_mismatch_warning"] is not None

        # Mismatch blocked without confirm=true
        blocked = await admin_client.post(
            "/api/v1/devices/bulk-assign-credential",
            json={"device_ids": [d1, d2], "credential_id": c1, "confirm": False},
        )
        assert blocked.status_code == 409

        # Succeeds with confirm=true and creates one AuditLog per device
        ok = await admin_client.post(
            "/api/v1/devices/bulk-assign-credential",
            json={"device_ids": [d1, d2], "credential_id": c1, "confirm": True},
        )
        assert ok.status_code == 200
        assert ok.json()["updated"] == 2

        # Bulk clear requires confirm=true
        clear_blocked = await admin_client.post(
            "/api/v1/devices/bulk-assign-credential",
            json={"device_ids": [d1], "credential_id": None, "confirm": False},
        )
        assert clear_blocked.status_code == 400

        clear_ok = await admin_client.post(
            "/api/v1/devices/bulk-assign-credential",
            json={"device_ids": [d1], "credential_id": None, "confirm": True},
        )
        assert clear_ok.status_code == 200

        logs_res = await admin_client.get("/api/v1/audit-logs?action=device.bulk_assign_credential")
        assert logs_res.status_code == 200
        assert len(logs_res.json()) == 3

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_n9_engineer_hides_username_and_audit_sanitizes_secrets(test_async_session):
    admin_client, _ = await _make_client_for_user(test_async_session, UserRole.ADMIN, "admin3@noc.local")
    async with admin_client:
        c = (await admin_client.post(
            "/api/v1/credentials",
            json={"name": "core-ssh", "username": "secret_user", "password": "SuperSecretPassword1!"},
        )).json()
        await admin_client.put("/api/v1/credentials/default", json={"credential_id": c["id"]})

    eng_client, _ = await _make_client_for_user(test_async_session, UserRole.ENGINEER, "eng3@noc.local")
    async with eng_client:
        res = await eng_client.get("/api/v1/credentials")
        assert res.status_code == 200
        assert res.json()[0]["name"] == "core-ssh"
        assert "username" not in res.json()[0]
        assert "password" not in res.json()[0]

    # Audit log must never retain secrets
    cleaned = sanitize_audit_details({"username": "u", "password": "p", "nested": {"enable_secret": "s", "ok": 1}})
    assert cleaned == {"username": "u", "nested": {"ok": 1}}

    logs = (await test_async_session.execute(select(AuditLog))).scalars().all()
    for log in logs:
        assert "SuperSecretPassword1!" not in str(log.details)

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_n2_sync_rules_and_cidr_validation(test_async_session):
    admin_client, _ = await _make_client_for_user(test_async_session, UserRole.ADMIN, "admin4@noc.local")
    async with admin_client:
        # Reject broader than /16
        bad_cidr = await admin_client.put(
            "/api/v1/devices/sync-policy",
            json={"default_cred_eligible_cidrs": ["10.0.0.0/8"], "sync_allowed_os_types": []},
        )
        assert bad_cidr.status_code == 422

        good_cidr = await admin_client.put(
            "/api/v1/devices/sync-policy",
            json={"default_cred_eligible_cidrs": ["192.168.10.0/24"], "sync_allowed_os_types": []},
        )
        assert good_cidr.status_code == 200

        c = (await admin_client.post(
            "/api/v1/credentials",
            json={"name": "def-ssh", "username": "noc", "password": "Pass123!"},
        )).json()
        await admin_client.put("/api/v1/credentials/default", json={"credential_id": c["id"]})

        # Mock LibreNMS returning 1 linux (skipped), 1 eligible switch, 1 unapproved switch
        mock_client = MagicMock()
        mock_client.reload_credentials_async = AsyncMock()
        mock_client.get_devices = AsyncMock(return_value=[
            {"device_id": 1, "hostname": "linux-box", "ip": "192.168.10.5", "os": "linux"},
            {"device_id": 2, "hostname": "sw-eligible", "ip": "192.168.10.20", "os": "vrp"},
            {"device_id": 3, "hostname": "sw-rogue", "ip": "172.16.5.20", "os": "ios"},
        ])
        svc = DeviceSyncService(librenms_client=mock_client)
        summary = await svc.sync_devices_async(test_async_session)
        assert summary["created"] == 2  # linux skipped

        devs = {d.hostname: d for d in (await test_async_session.execute(select(Device))).scalars().all()}
        assert "linux-box" not in devs
        assert devs["sw-eligible"].credential_id == c["id"]
        assert devs["sw-eligible"].review_state == "approved"
        assert devs["sw-rogue"].credential_id is None
        assert devs["sw-rogue"].review_state == "needs_review"

        # Pin host key on sw-eligible, then simulate IP change on sync -> must block change & clear host key
        devs["sw-eligible"].ssh_host_key_status = "approved"
        devs["sw-eligible"].ssh_host_key_fingerprint = "SHA256:abc"
        await test_async_session.commit()

        mock_client.get_devices = AsyncMock(return_value=[
            {"device_id": 2, "hostname": "sw-eligible", "ip": "192.168.99.99", "os": "vrp"},
        ])
        await svc.sync_devices_async(test_async_session)
        await test_async_session.refresh(devs["sw-eligible"])
        assert devs["sw-eligible"].ip_address == "192.168.10.20"
        assert devs["sw-eligible"].review_state == "needs_review"
        assert devs["sw-eligible"].ssh_host_key_status == "approved"
        assert devs["sw-eligible"].ssh_host_key_fingerprint == "SHA256:abc"

    app.dependency_overrides.clear()


def test_n1c_and_h2_driver_refuses_missing_or_corrupt_cred_and_unapproved_host_key():
    dev = SimpleNamespace(
        id=1, hostname="sw", ip_address="192.168.1.20", vendor="huawei_vrp",
        ssh_host_key_status="unverified", ssh_host_key_fingerprint=None, ssh_host_key_type=None,
    )
    with pytest.raises(PermissionError, match="No SSH credential assigned"):
        NetmikoDriver.build_connection_params(dev, None)

    bad_cred = SimpleNamespace(name="bad", username="noc", encrypted_password="not-valid-fernet-ciphertext", encrypted_enable_secret=None)
    with pytest.raises(PermissionError, match="No SSH credential assigned"):
        NetmikoDriver.build_connection_params(dev, bad_cred)

    import paramiko

    good_cred = SimpleNamespace(name="ok", username="noc", encrypted_password=encrypt_value("Pass123!"), encrypted_enable_secret=None)
    driver = NetmikoDriver()
    fake_key1 = paramiko.RSAKey.generate(2048)
    fake_key2 = paramiko.RSAKey.generate(2048)

    def _make_mock_connect(key_to_present):
        conn = MagicMock()
        def _fake_open():
            conn.key_policy.missing_host_key(None, dev.ip_address, key_to_present)
        conn._open.side_effect = _fake_open
        return conn

    with (
        patch("app.services.netmiko_driver.sync_acquire_device_lock", return_value=True),
        patch("app.services.netmiko_driver.sync_release_device_lock"),
        patch("app.services.netmiko_driver.ConnectHandler", return_value=_make_mock_connect(fake_key1)),
    ):
        res = driver.push_configuration(dev, "display version", credential=good_cred)
        assert res["status"] == "failed"
        assert "not approved" in res["error"]
        assert res["pending_host_key"][0] == fake_key1.get_name()

    # Approved key mismatch refuses connection on the same connection
    dev.ssh_host_key_status = "approved"
    dev.ssh_host_key_fingerprint = "SHA256:expected"
    with (
        patch("app.services.netmiko_driver.sync_acquire_device_lock", return_value=True),
        patch("app.services.netmiko_driver.sync_release_device_lock"),
        patch("app.services.netmiko_driver.ConnectHandler", return_value=_make_mock_connect(fake_key2)),
    ):
        res2 = driver.push_configuration(dev, "display version", credential=good_cred)
        assert res2["status"] == "failed"
        assert "mismatch" in res2["error"].lower()


@pytest.mark.asyncio
async def test_n2_device_group_admin_only_membership(test_async_session):
    admin_client, _ = await _make_client_for_user(test_async_session, UserRole.ADMIN, "admin5@noc.local")
    async with admin_client:
        grp = (await admin_client.post(
            "/api/v1/devices/groups",
            json={"name": "approved-core", "description": "Eligible", "is_default_cred_eligible": True},
        )).json()
        dev = (await admin_client.post(
            "/api/v1/devices",
            json={"hostname": "sw-grp-1", "ip_address": "192.168.50.10", "vendor": "cisco_ios"},
        )).json()

    eng_client, _ = await _make_client_for_user(test_async_session, UserRole.ENGINEER, "eng5@noc.local")
    async with eng_client:
        # Engineer cannot create an eligible group or modify membership of an eligible group
        r_create = await eng_client.post(
            "/api/v1/devices/groups",
            json={"name": "eng-eligible", "is_default_cred_eligible": True},
        )
        assert r_create.status_code == 403

        r_add = await eng_client.post(f"/api/v1/devices/groups/{grp['id']}/devices/{dev['id']}")
        assert r_add.status_code == 403

        r_del = await eng_client.delete(f"/api/v1/devices/groups/{grp['id']}/devices/{dev['id']}")
        assert r_del.status_code == 403

    app.dependency_overrides.clear()
