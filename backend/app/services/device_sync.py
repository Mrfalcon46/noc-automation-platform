"""
Device Inventory Synchronization Service.

Synchronizes network devices from LibreNMS into the local PostgreSQL database,
mapping vendor OS strings to Netmiko device drivers (cisco_ios, arista_eos, etc.).
"""

import ipaddress
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.json_utils import safe_json_loads
from app.core.logging import get_logger
from app.models.device import Credential, Device
from app.models.setting import AppSetting
from app.services.librenms import LibreNMSClient

logger = get_logger("device_sync")

NON_NETWORK_OS_TYPES = {
    "linux", "windows", "freebsd", "openbsd", "netbsd", "esxi", "vmware",
    "pfsense", "opnsense", "fortios", "fortigate", "panos", "paloalto",
    "asa", "cisco_asa", "checkpoint", "sophos", "vyos", "cumulus",
}


def _is_unspecified_ip(ip_str: str | None) -> bool:
    """Return True if ip_str is empty or an unspecified address (e.g. 0.0.0.0) without triggering B104."""
    if not ip_str:
        return True
    try:
        return ipaddress.ip_address(ip_str.strip()).is_unspecified
    except ValueError:
        return False


def is_ip_in_cidrs(ip_str: str | None, cidrs: list[str]) -> bool:
    """Return True if ip_str falls inside any CIDR in cidrs."""
    if not ip_str or not cidrs:
        return False
    try:
        addr = ipaddress.ip_address(ip_str.strip())
    except ValueError:
        return False
    for raw in cidrs:
        try:
            if addr in ipaddress.ip_network(raw.strip(), strict=False):
                return True
        except ValueError:
            continue
    return False


def _should_skip_os(os_name: str | None, allowed_os_types: list[str]) -> bool:
    """Skip non-network OS types (servers/firewalls) unless explicitly allowlisted by admin."""
    if not os_name:
        return False
    raw = str(os_name).lower().strip()
    if raw in {o.lower().strip() for o in allowed_os_types}:
        return False
    return raw in NON_NETWORK_OS_TYPES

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
    """Map a LibreNMS OS string to a Netmiko vendor driver, or 'unknown' if unrecognized (M7)."""
    if not os_str:
        return "unknown"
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

    return "unknown"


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

    # M7: Never fall back to hostname or truncate an FQDN into ip_address
    raw_ip = item.get("overwrite_ip") or item.get("ip") or ""
    ip_candidate = str(raw_ip).strip() if raw_ip else ""
    try:
        ip = str(ipaddress.ip_address(ip_candidate)) if ip_candidate else ""
    except ValueError:
        ip = ""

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

        # Look up default fallback SSH credential, CIDR allowlist, and allowed OS types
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

        cidr_setting = db.execute(
            select(AppSetting).where(AppSetting.key == "default_cred_eligible_cidrs")
        ).scalar_one_or_none()
        eligible_cidrs: list[str] = safe_json_loads(
            cidr_setting.value if cidr_setting else None, [], context="default_cred_eligible_cidrs"
        )

        os_setting = db.execute(
            select(AppSetting).where(AppSetting.key == "sync_allowed_os_types")
        ).scalar_one_or_none()
        allowed_os_types: list[str] = safe_json_loads(
            os_setting.value if os_setting else None, [], context="sync_allowed_os_types"
        )

        for item in raw_devices:
            if not isinstance(item, dict):
                continue

            raw_os = item.get("os") or item.get("os_name") or item.get("type")
            if _should_skip_os(raw_os, allowed_os_types):
                logger.info(f"Skipping non-network OS '{raw_os}' for {item.get('hostname', 'unknown')} during sync")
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
            matched_by_hostname = False
            if librenms_id:
                device = db.execute(
                    select(Device).where(Device.librenms_id == librenms_id)
                ).scalar_one_or_none()
            if not device and hostname:
                device = db.execute(
                    select(Device).where(Device.hostname == hostname)
                ).scalar_one_or_none()
                if device:
                    matched_by_hostname = True
            if not device and ip and not _is_unspecified_ip(ip):
                device = db.execute(
                    select(Device).where(Device.ip_address == ip)
                ).scalar_one_or_none()

            if device:
                ip_would_change = not _is_unspecified_ip(ip) and device.ip_address != ip
                has_sensitive_trust = device.credential_id is not None or device.ssh_host_key_status == "approved"
                if (ip_would_change or matched_by_hostname) and has_sensitive_trust and ip_would_change:
                    if getattr(device, "rejected_sync_ip", None) == ip:
                        device.last_seen_at = now
                        updated += 1
                        continue
                    # #5: Do not apply IP change when device has credential or approved host key
                    # Keep existing ssh_host_key approval intact; only flag needs_review and log
                    logger.warning(
                        f"Sync detected IP change ({device.ip_address} -> {ip}) for trusted device "
                        f"{device.hostname} (ID {device.id}); flagging needs_review."
                    )
                    device.review_state = "needs_review"
                    device.pending_new_ip = ip
                    device.last_seen_at = now
                    updated += 1
                    continue

                if has_sensitive_trust and vendor != "unknown" and device.vendor != vendor:
                    logger.warning(
                        f"Sync detected vendor change ({device.vendor} -> {vendor}) for trusted device "
                        f"{device.hostname} (ID {device.id}); flagging needs_review."
                    )
                    device.review_state = "needs_review"
                    device.last_seen_at = now
                    updated += 1
                    continue

                if librenms_id is not None:
                    device.librenms_id = librenms_id
                device.hostname = hostname
                if ip:
                    device.ip_address = ip
                if vendor != "unknown":
                    device.vendor = vendor
                device.hardware = hardware
                device.os_version = os_version
                device.location = location
                device.status = device_status
                device.last_seen_at = now
                updated += 1
            else:
                eligible = (vendor != "unknown") and bool(ip) and is_ip_in_cidrs(ip, eligible_cidrs)
                new_device = Device(
                    librenms_id=librenms_id,
                    hostname=hostname,
                    ip_address=ip or hostname[:45],
                    vendor=vendor,
                    hardware=hardware,
                    os_version=os_version,
                    location=location,
                    status=device_status,
                    review_state="approved" if eligible else "needs_review",
                    credential_id=default_cred_id if eligible else None,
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

        # Look up default fallback SSH credential, CIDR allowlist, and allowed OS types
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

        cidr_setting = await db.scalar(
            select(AppSetting).where(AppSetting.key == "default_cred_eligible_cidrs")
        )
        eligible_cidrs: list[str] = safe_json_loads(
            cidr_setting.value if cidr_setting else None, [], context="default_cred_eligible_cidrs"
        )

        os_setting = await db.scalar(
            select(AppSetting).where(AppSetting.key == "sync_allowed_os_types")
        )
        allowed_os_types: list[str] = safe_json_loads(
            os_setting.value if os_setting else None, [], context="sync_allowed_os_types"
        )

        for item in raw_devices:
            if not isinstance(item, dict):
                continue

            raw_os = item.get("os") or item.get("os_name") or item.get("type")
            if _should_skip_os(raw_os, allowed_os_types):
                logger.info(f"Skipping non-network OS '{raw_os}' for {item.get('hostname', 'unknown')} during async sync")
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
            matched_by_hostname = False
            if librenms_id:
                res = await db.execute(select(Device).where(Device.librenms_id == librenms_id))
                device = res.scalar_one_or_none()
            if not device and hostname:
                res = await db.execute(select(Device).where(Device.hostname == hostname))
                device = res.scalar_one_or_none()
                if device:
                    matched_by_hostname = True
            if not device and ip and not _is_unspecified_ip(ip):
                res = await db.execute(select(Device).where(Device.ip_address == ip))
                device = res.scalar_one_or_none()

            if device:
                ip_would_change = not _is_unspecified_ip(ip) and device.ip_address != ip
                has_sensitive_trust = device.credential_id is not None or device.ssh_host_key_status == "approved"
                if (ip_would_change or matched_by_hostname) and has_sensitive_trust and ip_would_change:
                    if getattr(device, "rejected_sync_ip", None) == ip:
                        device.last_seen_at = now
                        updated += 1
                        continue
                    logger.warning(
                        f"Async sync detected IP change ({device.ip_address} -> {ip}) for trusted device "
                        f"{device.hostname} (ID {device.id}); flagging needs_review."
                    )
                    device.review_state = "needs_review"
                    device.pending_new_ip = ip
                    device.last_seen_at = now
                    updated += 1
                    continue

                if has_sensitive_trust and vendor != "unknown" and device.vendor != vendor:
                    logger.warning(
                        f"Sync detected vendor change ({device.vendor} -> {vendor}) for trusted device "
                        f"{device.hostname} (ID {device.id}); flagging needs_review."
                    )
                    device.review_state = "needs_review"
                    device.last_seen_at = now
                    updated += 1
                    continue

                if librenms_id is not None:
                    device.librenms_id = librenms_id
                device.hostname = hostname
                if ip:
                    device.ip_address = ip
                if vendor != "unknown":
                    device.vendor = vendor
                device.hardware = hardware
                device.os_version = os_version
                device.location = location
                device.status = device_status
                device.last_seen_at = now
                updated += 1
            else:
                eligible = (vendor != "unknown") and bool(ip) and is_ip_in_cidrs(ip, eligible_cidrs)
                new_device = Device(
                    librenms_id=librenms_id,
                    hostname=hostname,
                    ip_address=ip or hostname[:45],
                    vendor=vendor,
                    hardware=hardware,
                    os_version=os_version,
                    location=location,
                    status=device_status,
                    review_state="approved" if eligible else "needs_review",
                    credential_id=default_cred_id if eligible else None,
                    last_seen_at=now,
                    created_at=now,
                )
                db.add(new_device)
                created += 1

        await db.commit()
        logger.info(f"Async device sync complete: {created} created, {updated} updated")
        return {"created": created, "updated": updated, "total_librenms": len(raw_devices)}


