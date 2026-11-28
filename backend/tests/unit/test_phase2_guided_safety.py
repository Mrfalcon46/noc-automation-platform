"""
Phase 2 Guided Builder Safety Tests (N3, N6, N11).
"""

import ipaddress

import pytest
from pydantic import ValidationError

from app.schemas.config_job import validate_guided_params
from app.services.template_engine import (
    TemplateEngine,
    render_guided_commands,
    validate_vendor_interface,
    verify_interface_exists_in_backup,
)


@pytest.mark.parametrize(
    "payload_text",
    [
        "Uplink\nreload",
        "Uplink\rerase startup-config",
        "Uplink\n",
        'Uplink "quoted"',
        "Uplink #comment",
        "Uplink;reload",
        "Uplink|show",
        "Uplink?help",
        "Uplink`id`",
        "Uplink\\test",
    ],
)
def test_n3_rejects_injection_and_trailing_newlines(payload_text):
    with pytest.raises((ValidationError, ValueError)):
        validate_guided_params(
            "interface",
            {
                "interface_name": "GigabitEthernet0/0/1",
                "description": payload_text,
                "admin_state": "shutdown",
                "speed": "auto",
            },
        )
    with pytest.raises((ValidationError, ValueError)):
        validate_guided_params(
            "hostname",
            {"hostname": "sw-01", "banner_motd": payload_text},
        )
    # Also rejected directly inside render_guided_commands (queued job defense)
    with pytest.raises((ValidationError, ValueError)):
        render_guided_commands(
            "huawei_vrp",
            "interface",
            {
                "interface_name": "GigabitEthernet0/0/1",
                "description": payload_text,
                "admin_state": "shutdown",
                "speed": "auto",
            },
        )


def test_n3_trailing_newline_in_identifiers_and_template_vars():
    with pytest.raises((ValidationError, ValueError)):
        validate_guided_params("vlan", {"vlan_id": 100, "name": "DATA\n", "mode": "access"})

    engine = TemplateEngine()
    with pytest.raises(ValueError, match="Reserved template variable"):
        engine.render("vlan {{ vlan_id }}", {"vlan_id": 10, "_credential_id": 99})
    with pytest.raises(ValueError, match="control characters"):
        engine.render("hostname {{ h }}", {"h": "sw1\nreload"})


@pytest.mark.parametrize(
    "unsupported_vendor",
    [
        "hp_procurve",
        "aruba_os",
        "mikrotik_routeros",
        "fortinet",
        "paloalto_panos",
        "vyos",
        "linux",
        "cisco_asa",
        "dell_os10",
    ],
)
def test_n6_rejects_unsupported_vendors(unsupported_vendor):
    with pytest.raises(ValueError, match="does not support vendor"):
        render_guided_commands(
            unsupported_vendor,
            "vlan",
            {"vlan_id": 100, "name": "DATA", "mode": "access"},
        )


def test_n6_junos_acl_and_route_and_action_validation():
    # Junos ACL honors protocol, source, destination, port and unique term
    out = render_guided_commands(
        "juniper_junos",
        "acl",
        {
            "acl_name": "EDGE_IN",
            "action": "discard",
            "protocol": "tcp",
            "source": "10.10.0.0/24",
            "destination": "192.168.1.10",
            "port": 443,
        },
    )
    assert "from protocol tcp" in out
    assert "from source-address 10.10.0.0/24" in out
    assert "from destination-address 192.168.1.10/32" in out
    assert "from destination-port 443" in out
    assert "then discard" in out

    # Cisco ACL requires permit/deny (not discard)
    with pytest.raises(ValueError, match="permit' or 'deny"):
        render_guided_commands(
            "cisco_ios",
            "acl",
            {
                "acl_name": "EDGE_IN",
                "action": "discard",
                "protocol": "tcp",
                "source": "any",
                "destination": "any",
                "port": 443,
            },
        )

    # Port not allowed on ICMP
    with pytest.raises((ValidationError, ValueError)):
        validate_guided_params(
            "acl",
            {
                "acl_name": "PING",
                "action": "permit",
                "protocol": "icmp",
                "source": "any",
                "destination": "any",
                "port": 80,
            },
        )

    # Route converts netmask to CIDR for Junos, rejects host bits and unconfirmed 0.0.0.0/0
    r_junos = render_guided_commands(
        "juniper_junos",
        "route",
        {"destination": "10.20.0.0", "netmask": "255.255.0.0", "next_hop": "192.168.1.1"},
    )
    assert r_junos == "set routing-options static route 10.20.0.0/16 next-hop 192.168.1.1"

    with pytest.raises((ValidationError, ValueError)):
        validate_guided_params(
            "route",
            {"destination": "10.20.0.1", "netmask": "255.255.0.0", "next_hop": "192.168.1.1"},
        )

    with pytest.raises((ValidationError, ValueError)):
        validate_guided_params(
            "route",
            {"destination": str(ipaddress.IPv4Address(0)), "netmask": str(ipaddress.IPv4Address(0)), "next_hop": "192.168.1.1", "confirm_default_route": False},
        )


def test_n11_no_silent_interface_rewriting_and_backup_existence_check():
    with pytest.raises(ValueError, match="Huawei VRP format"):
        validate_vendor_interface("huawei_vrp", "GigabitEthernet0/1")

    with pytest.raises(ValueError, match="Juniper Junos format"):
        validate_vendor_interface("juniper_junos", "GigabitEthernet0/0/1")

    assert validate_vendor_interface("huawei_vrp", "GigabitEthernet0/0/18") == "GigabitEthernet0/0/18"

    backup = "sysname HUAWEI\n#\ninterface GigabitEthernet0/0/18\n undo shutdown\n#\n"
    verify_interface_exists_in_backup("GigabitEthernet0/0/18", backup)
    with pytest.raises(ValueError, match="was not found in the device's latest configuration backup"):
        verify_interface_exists_in_backup("GigabitEthernet0/0/99", backup)


@pytest.mark.asyncio
async def test_api_rejects_both_raw_commands_and_guided_feature_with_422(test_async_session):
    from httpx import ASGITransport, AsyncClient
    from app.api.deps import get_current_user, get_db
    from app.core.security import hash_password
    from app.main import app
    from app.models.device import Device
    from app.models.user import User, UserRole

    user = User(email="eng-p2@noc.local", full_name="Eng", hashed_password=hash_password("Pass123!"), role=UserRole.ENGINEER, is_active=True)
    dev = Device(hostname="sw-p2", ip_address="192.168.1.20", vendor="huawei_vrp")
    test_async_session.add_all([user, dev])
    await test_async_session.flush()

    async def _db():
        yield test_async_session

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = lambda: user

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        r1 = await client.post(
            "/api/v1/config-jobs",
            json={
                "device_ids": [dev.id],
                "raw_commands": "sysname HACK",
                "guided_feature": "vlan",
                "guided_params": {"vlan_id": 100, "name": "DATA", "mode": "access"},
            },
        )
        assert r1.status_code == 422

        r2 = await client.post(
            "/api/v1/config-jobs/preview-diff",
            json={
                "device_id": dev.id,
                "raw_commands": "sysname HACK",
                "guided_feature": "vlan",
                "guided_params": {"vlan_id": 100, "name": "DATA", "mode": "access"},
            },
        )
        assert r2.status_code == 422

    app.dependency_overrides.clear()
