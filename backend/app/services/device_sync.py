"""
Device Inventory Synchronization Service.

Synchronizes network devices from LibreNMS into the local PostgreSQL database,
mapping vendor OS strings to Netmiko device drivers (cisco_ios, arista_eos, etc.).
"""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.device import Credential, Device
from app.models.setting import AppSetting
from app.services.librenms import LibreNMSClient

logger = get_logger("device_sync")

# Map LibreNMS OS strings to Netmiko device_type drivers
OS_VENDOR_MAP = {
    # Cisco
    "ios": "cisco_ios",
    "cisco_ios": "cisco_ios",
    "cisco": "cisco_ios",
    "iosxe": "cisco_xe",
    "ios-xe": "cisco_xe",
    "cisco_xe": "cisco_xe",
    "iosxr": "cisco_xr",
    "ios-xr": "cisco_xr",
    "cisco_xr": "cisco_xr",
    "nxos": "cisco_nxos",
    "nx-os": "cisco_nxos",
    "cisco_nxos": "cisco_nxos",
    "asa": "cisco_asa",
    "cisco_asa": "cisco_asa",
    # Arista
    "eos": "arista_eos",
    "arista": "arista_eos",
    "arista_eos": "arista_eos",
    # Juniper
    "junos": "juniper_junos",
    "juniper": "juniper_junos",
    "juniper_junos": "juniper_junos",
    # HP / Aruba
    "procurve": "hp_procurve",
    "aruba": "aruba_os",
    "arubaswitch": "aruba_os",
    "arubaos-cx": "aruba_os",
    "aoscx": "aruba_os",
    "comware": "hp_comware",
    "hp": "hp_procurve",
    "hpe": "hp_procurve",
    # MikroTik
    "routeros": "mikrotik_routeros",
    "mikrotik": "mikrotik_routeros",
    "mikrotik_routeros": "mikrotik_routeros",
    # Fortinet
    "fortios": "fortinet",
    "fortinet": "fortinet",
    # Palo Alto
    "panos": "paloalto_panos",
    "pan-os": "paloalto_panos",
    "paloalto": "paloalto_panos",
    "paloalto_panos": "paloalto_panos",
    # Dell
    "dell": "dell_os10",
    "dell_os10": "dell_os10",
    "force10": "dell_force10",
    "powerconnect": "dell_powerconnect",
    # Huawei
    "vrp": "huawei_vrp",
    "huawei": "huawei_vrp",
    # Linux / Open source
    "linux": "linux",
    "cumulus": "linux",
    "sonic": "linux",
    "vyos": "vyos",
    "edgeos": "vyos",
    "frr": "linux",
}


def map_os_to_vendor(os_str: str | None) -> str:
    """Map a LibreNMS OS string to a Netmiko vendor driver."""
    if not os_str:
        return "cisco_ios"
    raw = str(os_str).lower().strip()
    if raw in OS_VENDOR_MAP:
        return OS_VENDOR_MAP[raw]

    clean_os = raw.replace("-", "").replace("_", "")
    for k, v in OS_VENDOR_MAP.items():
        if clean_os == k.replace("-", "").replace("_", ""):
            return v

    # Fallback substring detection
    if "cisco" in clean_os or "ios" in clean_os:
        if "xr" in clean_os:
            return "cisco_xr"
        if "xe" in clean_os:
            return "cisco_xe"
        if "nx" in clean_os:
            return "cisco_nxos"
        if "asa" in clean_os:
            return "cisco_asa"
        return "cisco_ios"
    if "arista" in clean_os or "eos" in clean_os:
        return "arista_eos"
    if "juniper" in clean_os or "junos" in clean_os:
        return "juniper_junos"
    if "mikrotik" in clean_os or "routeros" in clean_os:
        return "mikrotik_routeros"
    if "forti" in clean_os:
        return "fortinet"
    if "palo" in clean_os or "pan" in clean_os:
        return "paloalto_panos"
    if "aruba" in clean_os or "procurve" in clean_os or "comware" in clean_os or "hp" in clean_os:
        return "hp_procurve"
    if "vyos" in clean_os or "edgeos" in clean_os:
        return "vyos"
    if "linux" in clean_os or "cumulus" in clean_os or "sonic" in clean_os:
        return "linux"

    return "cisco_ios"


def _extract_device_fields(item: dict[str, Any]) -> dict[str, Any]:
    """Helper to safely normalize device fields from varying LibreNMS payload versions."""
    raw_id = item.get("device_id") or item.get("id")
    librenms_id = None
    if raw_id is not None:
        try:
            librenms_id = int(raw_id)
        except (ValueError, TypeError):
            librenms_id = None

    hostname = (
        item.get("hostname")
        or item.get("sysName")
        or (f"device-{librenms_id}" if librenms_id else "unknown-device")
    )
    if isinstance(hostname, str):
        hostname = hostname.strip()

    raw_ip = item.get("overwrite_ip") or item.get("ip") or hostname or "0.0.0.0"
    ip = str(raw_ip).strip() if raw_ip else "0.0.0.0"
    if len(ip) > 45:
        ip = ip[:45]

    os_name = item.get("os") or item.get("os_name") or item.get("type")
    vendor = map_os_to_vendor(os_name)

    raw_hw = item.get("hardware") or item.get("model") or item.get("sysDescr") or "Network Switch"
    hardware = str(raw_hw)[:99] if raw_hw else "Network Switch"

    raw_ver = item.get("version") or item.get("os_version") or item.get("features") or "N/A"
    os_version = str(raw_ver)[:99] if raw_ver else "N/A"

    raw_loc = item.get("location") or item.get("sysLocation")
    if isinstance(raw_loc, dict):
        location = str(raw_loc.get("location") or raw_loc.get("name") or "Global DC")[:250]
    elif raw_loc:
        location = str(raw_loc)[:250]
    else:
        location = "Global DC"

    status_val = item.get("status", 1)
    disabled_val = item.get("disabled", 0)
    if str(disabled_val) in ("1", "true", "True") or str(status_val) in ("0", "false", "False", "down"):
        device_status = "down"
    else:
        device_status = "active"

    return {
        "librenms_id": librenms_id,
        "hostname": hostname,
        "ip": ip,
        "vendor": vendor,
        "hardware": hardware,
        "os_version": os_version,
        "location": location,
        "status": device_status,
    }


class DeviceSyncService:
    """Synchronizes device inventory between LibreNMS and local database."""

    def __init__(self, librenms_client: LibreNMSClient | None = None):
        self.client = librenms_client or LibreNMSClient()

    def sync_devices(self, db: Session) -> tuple[int, int]:
        """
        Fetch devices from LibreNMS and upsert them locally.
        Returns: (created_count, updated_count)
        """
        self.client.reload_credentials()
        raw_devices = self.client.sync_get_devices()
        logger.info(f"Retrieved {len(raw_devices)} devices from LibreNMS (sync)")

        created = 0
        updated = 0
        now = datetime.now(timezone.utc)

        # Look up default fallback SSH credential (if configured)
        default_cred_id: int | None = None
        default_setting = db.execute(
            select(AppSetting).where(AppSetting.key == "default_ssh_credential_id")
        ).scalar_one_or_none()
        if default_setting and default_setting.value and default_setting.value.isdigit():
            cred_exists = db.execute(
                select(Credential.id).where(Credential.id == int(default_setting.value))
            ).scalar_one_or_none()
            if cred_exists:
                default_cred_id = cred_exists

        for item in raw_devices:
            if not isinstance(item, dict):
                continue

            parsed = _extract_device_fields(item)
            librenms_id = parsed["librenms_id"]
            hostname = parsed["hostname"]
            ip = parsed["ip"]
            vendor = parsed["vendor"]
            hardware = parsed["hardware"]
            os_version = parsed["os_version"]
            location = parsed["location"]
            device_status = parsed["status"]

            # Match by librenms_id or hostname or ip
            device = None
            if librenms_id:
                device = db.execute(
                    select(Device).where(Device.librenms_id == librenms_id)
                ).scalar_one_or_none()
            if not device and hostname:
                device = db.execute(
                    select(Device).where(Device.hostname == hostname)
                ).scalar_one_or_none()
            if not device and ip and ip != "0.0.0.0":
                device = db.execute(
                    select(Device).where(Device.ip_address == ip)
                ).scalar_one_or_none()

            if device:
                if librenms_id is not None:
                    device.librenms_id = librenms_id
                device.hostname = hostname
                device.ip_address = ip
                device.vendor = vendor
                device.hardware = hardware
                device.os_version = os_version
                device.location = location
                device.status = device_status
                device.last_seen_at = now
                updated += 1
            else:
                new_device = Device(
                    librenms_id=librenms_id,
                    hostname=hostname,
                    ip_address=ip,
                    vendor=vendor,
                    hardware=hardware,
                    os_version=os_version,
                    location=location,
                    status=device_status,
                    credential_id=default_cred_id,
                    last_seen_at=now,
                    created_at=now,
                )
                db.add(new_device)
                created += 1

        db.commit()
        logger.info(f"Device sync complete: {created} created, {updated} updated")
        return created, updated

    async def sync_devices_async(self, db: AsyncSession) -> dict[str, Any]:
        """
        Fetch devices from LibreNMS asynchronously and upsert them locally using AsyncSession.
        Returns: {"created": created_count, "updated": updated_count, "total_librenms": total}
        """
        await self.client.reload_credentials_async(db)
        raw_devices = await self.client.get_devices()
        logger.info(f"Retrieved {len(raw_devices)} devices from LibreNMS (async)")

        created = 0
        updated = 0
        now = datetime.now(timezone.utc)

        # Look up default fallback SSH credential (if configured)
        default_cred_id: int | None = None
        default_setting = await db.scalar(
            select(AppSetting).where(AppSetting.key == "default_ssh_credential_id")
        )
        if default_setting and default_setting.value and default_setting.value.isdigit():
            cred_exists = await db.scalar(
                select(Credential.id).where(Credential.id == int(default_setting.value))
            )
            if cred_exists:
                default_cred_id = cred_exists

        for item in raw_devices:
            if not isinstance(item, dict):
                continue

            parsed = _extract_device_fields(item)
            librenms_id = parsed["librenms_id"]
            hostname = parsed["hostname"]
            ip = parsed["ip"]
            vendor = parsed["vendor"]
            hardware = parsed["hardware"]
            os_version = parsed["os_version"]
            location = parsed["location"]
            device_status = parsed["status"]

            device = None
            if librenms_id:
                res = await db.execute(select(Device).where(Device.librenms_id == librenms_id))
                device = res.scalar_one_or_none()
            if not device and hostname:
                res = await db.execute(select(Device).where(Device.hostname == hostname))
                device = res.scalar_one_or_none()
            if not device and ip and ip != "0.0.0.0":
                res = await db.execute(select(Device).where(Device.ip_address == ip))
                device = res.scalar_one_or_none()

            if device:
                if librenms_id is not None:
                    device.librenms_id = librenms_id
                device.hostname = hostname
                device.ip_address = ip
                device.vendor = vendor
                device.hardware = hardware
                device.os_version = os_version
                device.location = location
                device.status = device_status
                device.last_seen_at = now
                updated += 1
            else:
                new_device = Device(
                    librenms_id=librenms_id,
                    hostname=hostname,
                    ip_address=ip,
                    vendor=vendor,
                    hardware=hardware,
                    os_version=os_version,
                    location=location,
                    status=device_status,
                    credential_id=default_cred_id,
                    last_seen_at=now,
                    created_at=now,
                )
                db.add(new_device)
                created += 1

        await db.commit()
        logger.info(f"Async device sync complete: {created} created, {updated} updated")
        return {"created": created, "updated": updated, "total_librenms": len(raw_devices)}


