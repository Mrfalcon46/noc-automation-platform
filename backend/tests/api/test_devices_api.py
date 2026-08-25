"""
Integration tests for Devices and Device Groups REST API endpoints.
"""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_create_and_get_device(async_client: AsyncClient, auth_headers: dict):
    # Step 1: Create a device
    payload = {
        "hostname": "sw-leaf-01",
        "ip_address": "192.168.10.15",
        "vendor": "cisco_nxos",
        "hardware": "Nexus 9300",
        "location": "Rack B3",
        "status": "active",
    }
    response = await async_client.post("/api/v1/devices", json=payload, headers=auth_headers)
    assert response.status_code == 201
    created_device = response.json()
    assert created_device["hostname"] == "sw-leaf-01"
    assert created_device["vendor"] == "cisco_nxos"
    device_id = created_device["id"]

    # Step 2: Retrieve device by ID
    get_res = await async_client.get(f"/api/v1/devices/{device_id}", headers=auth_headers)
    assert get_res.status_code == 200
    assert get_res.json()["ip_address"] == "192.168.10.15"

    # Step 3: Update device location
    update_res = await async_client.put(
        f"/api/v1/devices/{device_id}",
        json={"location": "Rack B4 - Replaced"},
        headers=auth_headers,
    )
    assert update_res.status_code == 200
    assert update_res.json()["location"] == "Rack B4 - Replaced"

    # Step 4: List devices with search filter
    list_res = await async_client.get("/api/v1/devices?search=leaf", headers=auth_headers)
    assert list_res.status_code == 200
    devices = list_res.json()
    assert len(devices) >= 1
    assert devices[0]["hostname"] == "sw-leaf-01"


@pytest.mark.asyncio
async def test_create_and_list_device_group(async_client: AsyncClient, auth_headers: dict):
    # Step 1: Create a device group
    group_payload = {
        "name": "Datacenter Spines",
        "description": "Core spine switches for DC fabric",
    }
    response = await async_client.post("/api/v1/devices/groups", json=group_payload, headers=auth_headers)
    assert response.status_code == 201
    group_data = response.json()
    assert group_data["name"] == "Datacenter Spines"

    # Step 2: List groups
    list_res = await async_client.get("/api/v1/devices/groups", headers=auth_headers)
    assert list_res.status_code == 200
    groups = list_res.json()
    assert any(g["name"] == "Datacenter Spines" for g in groups)
