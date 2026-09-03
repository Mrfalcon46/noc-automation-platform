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
from app.models.device import Device
from app.services.librenms import LibreNMSClient

logger = get_logger("device_sync")

# Map LibreNMS OS strings to Netmiko device_type drivers
OS_VENDOR_MAP = {
    "ios": "cisco_ios",
    "iosxe": "cisco_xe",
    "iosxr": "cisco_xr",
    "nxos": "cisco_nxos",
    "eos": "arista_eos",
    "junos": "juniper_junos",
    "procurve": "hp_procurve",
    "comware": "hp_comware",
    "routeros": "mikrotik_routeros",
    "fortios": "fortinet",
    "panos": "paloalto_panos",
    "linux": "linux",
    "frr": "linux",
}


def map_os_to_vendor(os_str: str | None) -> str:
    """Map a LibreNMS OS string to a Netmiko vendor string."""
    if not os_str:
        return "cisco_ios"
    clean_os = os_str.lower().strip()
    return OS_VENDOR_MAP.get(clean_os, "cisco_ios")


class DeviceSyncService:
    """Synchronizes device inventory between LibreNMS and local database."""

    def __init__(self, librenms_client: LibreNMSClient | None = None):
        self.client = librenms_client or LibreNMSClient()

    def sync_devices(self, db: Session) -> tuple[int, int]:
        """
        Fetch devices from LibreNMS and upsert them locally.
        Returns: (created_count, updated_count)
        """
        raw_devices = self.client.sync_get_devices()
        logger.info(f"Retrieved {len(raw_devices)} devices from LibreNMS")

        created = 0
        updated = 0
        now = datetime.now(timezone.utc)

        for item in raw_devices:
            librenms_id = item.get("device_id")
            hostname = item.get("hostname") or item.get("sysName") or f"device-{librenms_id}"
            ip = item.get("ip") or item.get("hostname") or "0.0.0.0"  # nosec B104
            os_name = item.get("os")
            hardware = item.get("hardware")
            version = item.get("version")
            location = item.get("location")
            status_num = item.get("status", 1)  # 1 = up, 0 = down

            vendor = map_os_to_vendor(os_name)
            device_status = "active" if status_num == 1 else "down"

            # Match by librenms_id or hostname or ip
            device = None
            if librenms_id:
                device = db.execute(
                    select(Device).where(Device.librenms_id == librenms_id)
                ).scalar_one_or_none()
            if not device:
                device = db.execute(
                    select(Device).where(Device.hostname == hostname)
                ).scalar_one_or_none()
            if not device:
                device = db.execute(
                    select(Device).where(Device.ip_address == ip)
                ).scalar_one_or_none()

            if device:
                # Update existing device
                device.librenms_id = librenms_id
                device.hostname = hostname
                device.ip_address = ip
                device.vendor = vendor
                if hardware:
                    device.hardware = hardware
                if version:
                    device.os_version = version
                if location:
                    device.location = location
                device.status = device_status
                device.last_seen_at = now
                updated += 1
            else:
                # Create new device
                new_device = Device(
                    librenms_id=librenms_id,
                    hostname=hostname,
                    ip_address=ip,
                    vendor=vendor,
                    hardware=hardware,
                    os_version=version,
                    location=location,
                    status=device_status,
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
        raw_devices = await self.client.get_devices()
        logger.info(f"Retrieved {len(raw_devices)} devices from LibreNMS (async)")

        created = 0
        updated = 0
        now = datetime.now(timezone.utc)

        for item in raw_devices:
            librenms_id = item.get("device_id")
            hostname = item.get("hostname") or item.get("sysName") or f"device-{librenms_id}"
            ip = item.get("ip") or item.get("hostname") or "0.0.0.0"
            os_name = item.get("os")
            hardware = item.get("hardware")
            version = item.get("version")
            location = item.get("location")
            status_num = item.get("status", 1)

            vendor = map_os_to_vendor(os_name)
            device_status = "active" if status_num == 1 else "down"

            device = None
            if librenms_id:
                res = await db.execute(select(Device).where(Device.librenms_id == librenms_id))
                device = res.scalar_one_or_none()
            if not device:
                res = await db.execute(select(Device).where(Device.hostname == hostname))
                device = res.scalar_one_or_none()
            if not device:
                res = await db.execute(select(Device).where(Device.ip_address == ip))
                device = res.scalar_one_or_none()

            if device:
                device.librenms_id = librenms_id
                device.hostname = hostname
                device.ip_address = ip
                device.vendor = vendor
                if hardware:
                    device.hardware = hardware
                if version:
                    device.os_version = version
                if location:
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
                    os_version=version,
                    location=location,
                    status=device_status,
                    last_seen_at=now,
                    created_at=now,
                )
                db.add(new_device)
                created += 1

        await db.commit()
        logger.info(f"Async device sync complete: {created} created, {updated} updated")
        return {"created": created, "updated": updated, "total_librenms": len(raw_devices)}

