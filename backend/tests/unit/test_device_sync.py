"""
Unit tests for Device Inventory Synchronization & LibreNMS Payload Parsing.
"""

from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import select

from app.models.device import Device
from app.services.device_sync import (
    DeviceSyncService,
    _extract_device_fields,
    map_os_to_vendor,
)
from app.services.librenms import LibreNMSClient


def test_map_os_to_vendor():
    """Verify mapping of various LibreNMS OS strings to Netmiko device drivers."""
    assert map_os_to_vendor("ios") == "cisco_ios"
    assert map_os_to_vendor("iosxe") == "cisco_xe"
    assert map_os_to_vendor("ios-xe") == "cisco_xe"
    assert map_os_to_vendor("nxos") == "cisco_nxos"
    assert map_os_to_vendor("eos") == "arista_eos"
    assert map_os_to_vendor("arista") == "arista_eos"
    assert map_os_to_vendor("junos") == "juniper_junos"
    assert map_os_to_vendor("juniper") == "juniper_junos"
    assert map_os_to_vendor("procurve") == "hp_procurve"
    assert map_os_to_vendor("arubaswitch") == "aruba_os"
    assert map_os_to_vendor("routeros") == "mikrotik_routeros"
    assert map_os_to_vendor("fortios") == "fortinet"
    assert map_os_to_vendor("panos") == "paloalto_panos"
    assert map_os_to_vendor("dell") == "dell_os10"
    assert map_os_to_vendor("cumulus") == "linux"
    assert map_os_to_vendor("vyos") == "vyos"
    assert map_os_to_vendor(None) == "cisco_ios"
    assert map_os_to_vendor("unknown_brand_xyz") == "cisco_ios"


def test_extract_device_fields_edge_cases():
    """Verify robust extraction with edge case payloads from LibreNMS."""
    # String ID, overwrite_ip, dictionary location, disabled status
    item = {
        "device_id": "42",
        "hostname": "core-sw-01.corp",
        "sysName": "core-sw-01",
        "ip": "10.0.0.1",
        "overwrite_ip": "192.168.10.1",
        "os": "ios-xe",
        "hardware": "Cisco Catalyst 9300 48P" + "X" * 200,  # Long string test
        "version": "17.3.4b",
        "location": {"location": "Building 4, Room 102", "lat": 12.34},
        "status": 0,
        "disabled": 0,
    }
    extracted = _extract_device_fields(item)
    assert extracted["librenms_id"] == 42
    assert extracted["hostname"] == "core-sw-01.corp"
    assert extracted["ip"] == "192.168.10.1"  # Prioritizes overwrite_ip
    assert extracted["vendor"] == "cisco_xe"
    assert len(extracted["hardware"]) <= 99
    assert extracted["location"] == "Building 4, Room 102"
    assert extracted["status"] == "down"


@pytest.mark.asyncio
async def test_sync_devices_async(test_async_session):
    """Test full asynchronous device upsert logic."""
    mock_client = MagicMock(spec=LibreNMSClient)
    mock_client.reload_credentials_async = AsyncMock()
    mock_client.get_devices = AsyncMock(
        return_value=[
            {
                "device_id": 101,
                "hostname": "test-sync-switch-01",
                "ip": "10.10.10.1",
                "os": "eos",
                "hardware": "Arista 7050SX",
                "version": "4.25.0F",
                "location": "Datacenter Rack 5",
                "status": 1,
            },
            {
                "device_id": 102,
                "hostname": "test-sync-switch-02",
                "ip": "10.10.10.2",
                "os": "junos",
                "hardware": "Juniper QFX5100",
                "version": "18.4R1",
                "location": "Datacenter Rack 6",
                "status": 1,
            },
        ]
    )

    service = DeviceSyncService(librenms_client=mock_client)
    res = await service.sync_devices_async(test_async_session)

    assert res["created"] == 2
    assert res["total_librenms"] == 2

    # Verify devices in DB
    dev1 = await test_async_session.scalar(select(Device).where(Device.librenms_id == 101))
    assert dev1 is not None
    assert dev1.hostname == "test-sync-switch-01"
    assert dev1.vendor == "arista_eos"
    assert dev1.status == "active"

    # Second sync should update, not duplicate
    mock_client.get_devices = AsyncMock(
        return_value=[
            {
                "device_id": 101,
                "hostname": "test-sync-switch-01-renamed",
                "ip": "10.10.10.1",
                "os": "eos",
                "status": 0,
            }
        ]
    )
    res2 = await service.sync_devices_async(test_async_session)
    assert res2["created"] == 0
    assert res2["updated"] == 1

    await test_async_session.refresh(dev1)
    assert dev1.hostname == "test-sync-switch-01-renamed"
    assert dev1.status == "down"
