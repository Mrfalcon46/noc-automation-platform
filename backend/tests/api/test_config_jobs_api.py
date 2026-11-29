"""
Integration tests for Config Templates and Config Jobs REST API endpoints.
"""

from unittest.mock import patch

import pytest
from app.models.device import Device
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.mark.asyncio
async def test_templates_crud_and_preview(
    async_client: AsyncClient,
    test_async_session: AsyncSession,
    auth_headers: dict,
):
    # Step 1: Create template
    payload = {
        "name": "BGP Peer Provisioning",
        "description": "Configure eBGP neighbor peering",
        "vendor": "cisco_ios",
        "content": "router bgp {{ local_asn }}\n neighbor {{ peer_ip }} remote-as {{ remote_asn }}\n",
        "variables_schema": {
            "local_asn": {"type": "integer", "required": True},
            "peer_ip": {"type": "string", "required": True},
            "remote_asn": {"type": "integer", "required": True},
        },
    }
    create_res = await async_client.post("/api/v1/templates", json=payload, headers=auth_headers)
    assert create_res.status_code == 201
    tmpl = create_res.json()
    assert tmpl["name"] == "BGP Peer Provisioning"
    tmpl_id = tmpl["id"]

    # Step 2: List templates
    list_res = await async_client.get("/api/v1/templates", headers=auth_headers)
    assert list_res.status_code == 200
    assert any(t["id"] == tmpl_id for t in list_res.json())

    # Step 3: Test live template preview endpoint
    preview_res = await async_client.post(
        "/api/v1/templates/preview",
        json={
            "template_content": "hostname {{ new_hostname }}\n",
            "variables": {"new_hostname": "sw-access-floor2"},
        },
        headers=auth_headers,
    )
    assert preview_res.status_code == 200
    assert "hostname sw-access-floor2" in preview_res.json()["rendered_config"]


@pytest.mark.asyncio
async def test_submit_config_job(
    async_client: AsyncClient,
    test_async_session: AsyncSession,
    auth_headers: dict,
):
    # Seed a test device
    dev = Device(
        hostname="sw-edge-01",
        ip_address="10.20.30.40",
        vendor="cisco_ios",
        status="active",
    )
    test_async_session.add(dev)
    await test_async_session.flush()

    job_payload = {
        "raw_commands": "ntp server 192.168.1.50\nlogging host 192.168.1.60\n",
        "device_ids": [dev.id],
    }

    with patch("app.tasks.config_tasks.execute_config_job_task.delay") as mock_delay:
        mock_delay.return_value.id = "mock-task-id-123"

        response = await async_client.post("/api/v1/config-jobs", json=job_payload, headers=auth_headers)
        assert response.status_code == 202
        job_data = response.json()
        assert job_data["status"] == "pending"
        assert job_data["total_devices"] == 1
        assert "job_id" in job_data
        mock_delay.assert_called_once()


@pytest.mark.asyncio
async def test_preview_config_diff(
    async_client: AsyncClient,
    test_async_session: AsyncSession,
    auth_headers: dict,
):
    from app.models.config_job import ConfigBackup

    dev = Device(
        hostname="sw-core-diff",
        ip_address="10.50.60.70",
        vendor="cisco_ios",
        status="active",
    )
    test_async_session.add(dev)
    await test_async_session.flush()

    backup = ConfigBackup(
        device_id=dev.id,
        config_text="hostname sw-core-diff\nvlan 10\n name OLD_DATA\n",
        backup_type="pre_change",
    )
    test_async_session.add(backup)
    await test_async_session.flush()

    preview_payload = {
        "device_id": dev.id,
        "raw_commands": "vlan 20\n name NEW_VOIP\n",
    }

    res = await async_client.post("/api/v1/config-jobs/preview-diff", json=preview_payload, headers=auth_headers)
    assert res.status_code == 200
    data = res.json()
    assert data["hostname"] == "sw-core-diff"
    assert data["baseline_source"] == "latest_backup"
    assert "diff" in data
    assert "+vlan 20" in data["diff"]


@pytest.mark.asyncio
async def test_rollback_from_backup(
    async_client: AsyncClient,
    test_async_session: AsyncSession,
    auth_headers: dict,
):
    from app.models.config_job import ConfigBackup, ConfigJob, ConfigResult

    dev = Device(
        hostname="sw-rollback-01",
        ip_address="10.80.90.100",
        vendor="cisco_ios",
        status="active",
    )
    test_async_session.add(dev)
    await test_async_session.flush()

    orig_job = ConfigJob(
        job_id="orig-rb-test-01",
        raw_commands="ntp server 10.0.0.5",
        status="completed",
        total_devices=1,
    )
    test_async_session.add(orig_job)
    await test_async_session.flush()
    backup = ConfigBackup(
        device_id=dev.id,
        config_text="hostname sw-rollback-01\n",
        backup_type="pre_change",
        job_id=orig_job.id,
    )
    test_async_session.add(backup)
    await test_async_session.flush()
    test_async_session.add(
        ConfigResult(
            job_id=orig_job.id,
            device_id=dev.id,
            status="success",
            rendered_config="ntp server 10.0.0.5",
            backup_id=backup.id,
        )
    )
    await test_async_session.flush()

    prev = await async_client.post(
        f"/api/v1/config-jobs/backups/{backup.id}/rollback",
        headers=auth_headers,
        json={"confirm": False},
    )
    assert prev.status_code == 202
    preview_hash = prev.json()["preview_hash"]

    with patch("app.tasks.config_tasks.execute_config_job_task.delay") as mock_delay:
        res = await async_client.post(
            f"/api/v1/config-jobs/backups/{backup.id}/rollback",
            headers=auth_headers,
            json={"confirm": True, "preview_hash": preview_hash},
        )
        assert res.status_code == 202
        data = res.json()
        assert data["target_device_id"] == dev.id
        assert data["backup_id"] == backup.id
        assert data["mode"] == "executed"
        assert "Rollback job dispatched" in data["message"]
        mock_delay.assert_called_once()
