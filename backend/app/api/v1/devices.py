"""
Devices & Device Groups REST API Endpoints.

  GET    /api/v1/devices              → List devices with filtering & search
  POST   /api/v1/devices              → Create a new device manually
  GET    /api/v1/devices/{id}         → Get device details
  PUT    /api/v1/devices/{id}         → Update device details
  DELETE /api/v1/devices/{id}         → Remove device
  POST   /api/v1/devices/sync         → Trigger device synchronization from LibreNMS
  GET    /api/v1/devices/groups       → List all device groups
  POST   /api/v1/devices/groups       → Create a new device group
"""

import asyncio
import ipaddress
import json
import re
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, get_db, require_role
from app.config import get_settings
from app.core.encryption import encrypt_value
from app.core.json_utils import safe_json_loads
from app.models.config_job import ConfigBackup
from app.models.device import Credential, Device, DeviceGroup, device_group_members
from app.models.setting import AppSetting
from app.models.user import User, UserRole
from app.schemas.device import (
    BulkCredentialAssignRequest,
    DeviceCreate,
    DeviceGroupCreate,
    DeviceGroupResponse,
    DeviceGroupUpdate,
    DeviceResponse,
    DeviceUpdate,
)
from app.services.audit_service import record_audit_log
from app.services.backup_redaction import redact_config_secrets
from app.services.device_sync import DeviceSyncService, is_ip_in_cidrs
from app.services.librenms import LibreNMSClient
from app.services.netmiko_driver import NetmikoDriver, scan_ssh_host_key
from app.tasks.device_tasks import sync_devices_task

router = APIRouter()

DEFAULT_CRED_CIDRS_KEY = "default_cred_eligible_cidrs"
SYNC_ALLOWED_OS_KEY = "sync_allowed_os_types"


class SyncPolicyUpdateRequest(BaseModel):
    default_cred_eligible_cidrs: list[str] = Field(default_factory=list)
    sync_allowed_os_types: list[str] = Field(default_factory=list)


class HostKeyApproveRequest(BaseModel):
    fingerprint: str | None = None
    key_type: str | None = None


def _validate_cidrs(cidrs: list[str]) -> list[str]:
    """Validate CIDR allowlist entries and reject ranges broader than /16."""
    normalized: list[str] = []
    for raw in cidrs:
        c = raw.strip()
        if not c:
            continue
        try:
            net = ipaddress.ip_network(c, strict=False)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid CIDR '{c}': {exc}",
            ) from exc
        if net.version == 4 and net.prefixlen < 16:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"CIDR '{c}' is broader than /16 (prefixlen {net.prefixlen} < 16 is not allowed)",
            )
        if net.version == 6 and net.prefixlen < 64:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"IPv6 CIDR '{c}' is broader than /64",
            )
        normalized.append(str(net))
    return normalized


# ── Device Groups ────────────────────────────────────────────────
@router.get("/groups", response_model=list[DeviceGroupResponse])
async def list_device_groups(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """List all device groups with member device counts."""
    query = (
        select(
            DeviceGroup,
            func.count(device_group_members.c.device_id).label("device_count"),
        )
        .outerjoin(device_group_members, DeviceGroup.id == device_group_members.c.group_id)
        .group_by(DeviceGroup.id)
        .order_by(DeviceGroup.name.asc())
    )
    result = await db.execute(query)
    groups = []
    for group, count in result.all():
        group_dict = {
            "id": group.id,
            "name": group.name,
            "description": group.description,
            "is_default_cred_eligible": group.is_default_cred_eligible,
            "created_at": group.created_at,
            "device_count": count,
        }
        groups.append(group_dict)
    return groups


@router.post("/groups", response_model=DeviceGroupResponse, status_code=status.HTTP_201_CREATED)
async def create_device_group(
    payload: DeviceGroupCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Create a new device grouping. Setting is_default_cred_eligible is Admin-only."""
    if payload.is_default_cred_eligible and current_user.role != UserRole.ADMIN:
        await record_audit_log(
            db, actor=current_user, action="device_group.create_eligible", target_type="device_group", outcome="denied",
            details={"name": payload.name},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators may mark a device group as eligible for default credentials",
        )

    existing = await db.execute(select(DeviceGroup).where(DeviceGroup.name == payload.name))
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Device group '{payload.name}' already exists",
        )

    group = DeviceGroup(
        name=payload.name,
        description=payload.description,
        is_default_cred_eligible=payload.is_default_cred_eligible,
    )
    db.add(group)
    await db.flush()
    await db.commit()
    await db.refresh(group)
    return {
        "id": group.id,
        "name": group.name,
        "description": group.description,
        "is_default_cred_eligible": group.is_default_cred_eligible,
        "created_at": group.created_at,
        "device_count": 0,
    }


@router.put("/groups/{group_id}", response_model=DeviceGroupResponse)
async def update_device_group(
    group_id: int,
    payload: DeviceGroupUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Update a device group. Changing is_default_cred_eligible is Admin-only."""
    group = await db.scalar(select(DeviceGroup).where(DeviceGroup.id == group_id))
    if not group:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device group not found")

    updates = payload.model_dump(exclude_unset=True)
    if "is_default_cred_eligible" in updates and current_user.role != UserRole.ADMIN:
        await record_audit_log(
            db, actor=current_user, action="device_group.update_eligible", target_type="device_group",
            target_id=group_id, outcome="denied", details=updates,
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators may modify default credential eligibility on a group",
        )

    for k, v in updates.items():
        setattr(group, k, v)
    await db.flush()
    if "is_default_cred_eligible" in updates:
        await record_audit_log(
            db, actor=current_user, action="device_group.update_eligible", target_type="device_group",
            target_id=group.id, details={"is_default_cred_eligible": group.is_default_cred_eligible},
        )
    await db.commit()
    await db.refresh(group)
    count = await db.scalar(
        select(func.count(device_group_members.c.device_id)).where(device_group_members.c.group_id == group.id)
    )
    return {
        "id": group.id,
        "name": group.name,
        "description": group.description,
        "is_default_cred_eligible": group.is_default_cred_eligible,
        "created_at": group.created_at,
        "device_count": count or 0,
    }


@router.post("/groups/{group_id}/devices/{device_id}")
async def add_device_to_group(
    group_id: int,
    device_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Add a device to a group. Membership changes on default-cred-eligible groups are Admin-only."""
    group = await db.scalar(select(DeviceGroup).where(DeviceGroup.id == group_id))
    if not group:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device group not found")
    if group.is_default_cred_eligible and current_user.role != UserRole.ADMIN:
        await record_audit_log(
            db, actor=current_user, action="device_group.add_member", target_type="device_group",
            target_id=group_id, outcome="denied", details={"device_id": device_id},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators may modify membership of a default-credential-eligible group",
        )
    dev = await db.scalar(select(Device).where(Device.id == device_id))
    if not dev:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    exists = await db.execute(
        select(device_group_members).where(
            device_group_members.c.group_id == group_id,
            device_group_members.c.device_id == device_id,
        )
    )
    if not exists.first():
        await db.execute(device_group_members.insert().values(group_id=group_id, device_id=device_id))
        await record_audit_log(
            db, actor=current_user, action="device_group.add_member", target_type="device_group",
            target_id=group_id, details={"device_id": device_id},
        )
        await db.commit()
    return {"group_id": group_id, "device_id": device_id, "status": "added"}


@router.delete("/groups/{group_id}/devices/{device_id}")
async def remove_device_from_group(
    group_id: int,
    device_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Remove a device from a group. Membership changes on default-cred-eligible groups are Admin-only."""
    group = await db.scalar(select(DeviceGroup).where(DeviceGroup.id == group_id))
    if not group:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device group not found")
    if group.is_default_cred_eligible and current_user.role != UserRole.ADMIN:
        await record_audit_log(
            db, actor=current_user, action="device_group.remove_member", target_type="device_group",
            target_id=group_id, outcome="denied", details={"device_id": device_id},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators may modify membership of a default-credential-eligible group",
        )
    await db.execute(
        device_group_members.delete().where(
            device_group_members.c.group_id == group_id,
            device_group_members.c.device_id == device_id,
        )
    )
    await record_audit_log(
        db, actor=current_user, action="device_group.remove_member", target_type="device_group",
        target_id=group_id, details={"device_id": device_id},
    )
    await db.commit()
    return {"group_id": group_id, "device_id": device_id, "status": "removed"}


# ── Admin Sync & Eligibility Policy (#7) ─────────────────────────
@router.get("/sync-policy")
async def get_sync_policy(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Get admin-configured CIDR allowlist and allowed OS types for LibreNMS sync."""
    cidr_setting = await db.scalar(select(AppSetting).where(AppSetting.key == DEFAULT_CRED_CIDRS_KEY))
    os_setting = await db.scalar(select(AppSetting).where(AppSetting.key == SYNC_ALLOWED_OS_KEY))
    cidrs = safe_json_loads(cidr_setting.value if cidr_setting else None, [], context=DEFAULT_CRED_CIDRS_KEY)
    allowed_os = safe_json_loads(os_setting.value if os_setting else None, [], context=SYNC_ALLOWED_OS_KEY)
    settings = get_settings()
    return {
        "default_cred_eligible_cidrs": cidrs,
        "sync_allowed_os_types": allowed_os,
        "ssh_verify_host_keys": settings.SSH_VERIFY_HOST_KEYS,
        "ssh_host_key_mode": settings.SSH_HOST_KEY_MODE,
    }


@router.put("/sync-policy")
async def update_sync_policy(
    payload: SyncPolicyUpdateRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Update CIDR allowlist (rejects broader than /16) and allowed OS types (Admin only)."""
    validated_cidrs = _validate_cidrs(payload.default_cred_eligible_cidrs)
    cleaned_os = [o.strip().lower() for o in payload.sync_allowed_os_types if o.strip()]

    for key, val, desc in (
        (DEFAULT_CRED_CIDRS_KEY, json.dumps(validated_cidrs), "CIDR allowlist eligible for default SSH credential"),
        (SYNC_ALLOWED_OS_KEY, json.dumps(cleaned_os), "Explicitly allowed OS types during LibreNMS sync"),
    ):
        setting = await db.scalar(select(AppSetting).where(AppSetting.key == key))
        if setting:
            setting.value = val
            setting.updated_by_id = current_user.id
        else:
            db.add(AppSetting(key=key, value=val, description=desc, is_secret=False, updated_by_id=current_user.id))

    await record_audit_log(
        db, actor=current_user, action="sync_policy.update", target_type="app_setting",
        details={"default_cred_eligible_cidrs": validated_cidrs, "sync_allowed_os_types": cleaned_os},
    )
    await db.commit()
    return {"default_cred_eligible_cidrs": validated_cidrs, "sync_allowed_os_types": cleaned_os}


# ── Devices CRUD ─────────────────────────────────────────────────
@router.get("", response_model=list[DeviceResponse])
async def list_devices(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    search: str | None = Query(None, description="Search hostname or IP address"),
    vendor: str | None = Query(None, description="Filter by vendor driver (cisco_ios, arista_eos)"),
    status: str | None = Query(None, description="Filter by status (active, down, maintenance)"),
    review_state: str | None = Query(None, description="Filter by review_state (approved, needs_review)"),
    site_id: int | None = Query(None, description="Filter by site ID"),
    group_id: int | None = Query(None, description="Filter by device group ID"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
):
    """List network devices with filtering, grouping, and search."""
    query = select(Device).order_by(Device.hostname.asc())

    if search:
        query = query.where(
            or_(
                Device.hostname.ilike(f"%{search}%"),
                Device.ip_address.ilike(f"%{search}%"),
            )
        )
    if vendor:
        query = query.where(Device.vendor == vendor)
    if status:
        query = query.where(Device.status == status)
    if review_state:
        query = query.where(Device.review_state == review_state)
    if site_id:
        query = query.where(Device.site_id == site_id)
    if group_id:
        query = query.join(Device.groups).where(DeviceGroup.id == group_id).distinct()

    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    return result.scalars().all()


@router.post("", response_model=DeviceResponse, status_code=status.HTTP_201_CREATED)
async def create_device(
    payload: DeviceCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Add a new network device manually (Admin only, since ip_address/credential_id are security-sensitive)."""
    if current_user.role != UserRole.ADMIN:
        await record_audit_log(
            db, actor=current_user, action="device.create", target_type="device", outcome="denied",
            details={"hostname": payload.hostname, "ip_address": payload.ip_address, "credential_id": payload.credential_id},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators may create devices or set device IP addresses and credentials",
        )

    device = Device(
        hostname=payload.hostname,
        ip_address=payload.ip_address,
        vendor=payload.vendor,
        hardware=payload.hardware,
        os_version=payload.os_version,
        location=payload.location,
        status=payload.status,
        review_state="approved",
        site_id=payload.site_id,
        credential_id=payload.credential_id,
        librenms_id=payload.librenms_id,
    )
    db.add(device)
    await db.flush()
    await record_audit_log(
        db, actor=current_user, action="device.create", target_type="device", target_id=device.id,
        details={"hostname": device.hostname, "ip_address": device.ip_address, "credential_id": device.credential_id},
    )
    await db.commit()
    await db.refresh(device)
    return device


@router.post("/bulk-assign-credential")
async def bulk_assign_credential(
    payload: BulkCredentialAssignRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Assign (or clear) an SSH credential across multiple devices (Admin only, audited, dry_run & confirm)."""
    if current_user.role != UserRole.ADMIN:
        await record_audit_log(
            db, actor=current_user, action="device.bulk_assign_credential", target_type="device", outcome="denied",
            details={"device_ids": payload.device_ids, "credential_id": payload.credential_id},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators may bulk-assign SSH credentials",
        )

    settings = get_settings()
    if len(payload.device_ids) > settings.BULK_ASSIGN_MAX_DEVICES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Bulk assign exceeds maximum of {settings.BULK_ASSIGN_MAX_DEVICES} devices per request",
        )

    cred: Credential | None = None
    if payload.credential_id is not None:
        cred = await db.scalar(select(Credential).where(Credential.id == payload.credential_id))
        if not cred:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Credential not found")

    target_devices = (
        await db.execute(select(Device).where(Device.id.in_(payload.device_ids)).order_by(Device.id.asc()))
    ).scalars().all()
    if not target_devices:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No matching devices found")

    # Vendor mismatch detection: credential.allowed_vendors OR spanning >1 vendor
    mismatch_warnings: list[str] = []
    vendors_in_selection = sorted({d.vendor for d in target_devices})
    if cred and cred.allowed_vendors:
        disallowed = [d for d in target_devices if d.vendor not in cred.allowed_vendors]
        if disallowed:
            mismatch_warnings.append(
                f"Credential '{cred.name}' only allows {cred.allowed_vendors}, but selection includes: "
                + ", ".join(f"{d.hostname} ({d.vendor})" for d in disallowed[:5])
            )
    if len(vendors_in_selection) > 1:
        mismatch_warnings.append(f"Selected devices span multiple vendors: {', '.join(vendors_in_selection)}")

    if payload.dry_run:
        return {
            "dry_run": True,
            "count": len(target_devices),
            "credential_id": payload.credential_id,
            "vendor_mismatch_warning": "; ".join(mismatch_warnings) if mismatch_warnings else None,
            "devices": [
                {
                    "id": d.id,
                    "hostname": d.hostname,
                    "ip_address": d.ip_address,
                    "vendor": d.vendor,
                    "current_credential_id": d.credential_id,
                }
                for d in target_devices
            ],
        }

    if payload.credential_id is None and not payload.confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Bulk clearing credentials requires explicit confirm=true",
        )

    if mismatch_warnings and not payload.confirm:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Vendor mismatch detected ({'; '.join(mismatch_warnings)}). Resubmit with confirm=true to proceed.",
        )

    updated_count = 0
    for d in target_devices:
        old_cred_id = d.credential_id
        d.credential_id = payload.credential_id
        updated_count += 1
        await record_audit_log(
            db,
            actor=current_user,
            action="device.bulk_assign_credential",
            target_type="device",
            target_id=d.id,
            details={
                "hostname": d.hostname,
                "ip_address": d.ip_address,
                "old_credential_id": old_cred_id,
                "new_credential_id": payload.credential_id,
            },
        )
    await db.commit()
    return {"dry_run": False, "updated": updated_count, "credential_id": payload.credential_id}


@router.get("/{device_id}", response_model=DeviceResponse)
async def get_device(
    device_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Get single device details."""
    result = await db.execute(select(Device).where(Device.id == device_id))
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Device with ID {device_id} not found",
        )
    return device


@router.get("/{device_id}/ports")
async def get_device_ports(
    device_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Fetch switch ports from LibreNMS API, falling back to latest ConfigBackup interfaces."""
    device = await db.scalar(select(Device).where(Device.id == device_id))
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")

    ports_out: list[dict[str, str]] = []
    seen_names: set[str] = set()

    try:
        client = LibreNMSClient()
        await client.reload_credentials_async(db)
        target = device.librenms_id or device.hostname
        raw_ports = await client.get_device_ports(target)
        for p in raw_ports:
            if not isinstance(p, dict):
                continue
            name = str(p.get("ifName") or p.get("ifDescr") or "").strip()
            if not name or name.lower().startswith(("null", "inloopback")):
                continue
            if name in seen_names:
                continue
            seen_names.add(name)
            ports_out.append({
                "name": name,
                "alias": str(p.get("ifAlias") or "").strip(),
                "oper_status": str(p.get("ifOperStatus") or "").strip(),
                "admin_status": str(p.get("ifAdminStatus") or "").strip(),
                "source": "librenms",
            })
    except Exception:
        pass

    if not ports_out:
        latest_bk = await db.scalar(
            select(ConfigBackup)
            .where(ConfigBackup.device_id == device.id)
            .order_by(ConfigBackup.created_at.desc())
            .limit(1)
        )
        if latest_bk and latest_bk.config_text:
            for line in latest_bk.config_text.splitlines():
                m = re.match(r"^\s*interface\s+(\S+)", line, re.IGNORECASE)
                if m:
                    name = m.group(1).strip()
                    if name not in seen_names and not name.lower().startswith(("null", "inloopback")):
                        seen_names.add(name)
                        ports_out.append({
                            "name": name,
                            "alias": "",
                            "oper_status": "",
                            "admin_status": "",
                            "source": "backup",
                        })

    return ports_out


@router.put("/{device_id}", response_model=DeviceResponse)
async def update_device(
    device_id: int,
    payload: DeviceUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Update device properties. Changing ip_address, credential_id, or review_state is Admin-only."""
    result = await db.execute(select(Device).where(Device.id == device_id))
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Device with ID {device_id} not found",
        )

    updates = payload.model_dump(exclude_unset=True)
    if current_user.role != UserRole.ADMIN and any(k in updates for k in ("credential_id", "ip_address", "review_state")):
        await record_audit_log(
            db, actor=current_user, action="device.update_restricted_fields", target_type="device",
            target_id=device.id, outcome="denied", details={"fields": list(updates.keys())},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators may modify credential_id, ip_address, or review_state",
        )

    old_cred = device.credential_id
    old_ip = device.ip_address
    for field, value in updates.items():
        setattr(device, field, value)

    # Clear host key approval if IP address changed (#2)
    if "ip_address" in updates and updates["ip_address"] != old_ip:
        device.ssh_host_key_fingerprint = None
        device.ssh_host_key_type = None
        device.ssh_host_key_status = "unverified"
        device.ssh_host_key_pending_fingerprint = None
        device.ssh_host_key_pending_type = None

    await db.flush()
    if "credential_id" in updates or ("ip_address" in updates and updates["ip_address"] != old_ip):
        await record_audit_log(
            db, actor=current_user, action="device.update", target_type="device", target_id=device.id,
            details={"old_credential_id": old_cred, "new_credential_id": device.credential_id, "old_ip": old_ip, "new_ip": device.ip_address},
        )
    await db.commit()
    await db.refresh(device)
    return device


@router.post("/{device_id}/scan-host-key", response_model=DeviceResponse)
async def scan_device_host_key(
    device_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Scan SSH host key with no credentials and record as pending for admin approval."""
    device = await db.scalar(select(Device).where(Device.id == device_id))
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    try:
        key_type, fingerprint = await asyncio.to_thread(scan_ssh_host_key, device.ip_address, vendor=device.vendor)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"SSH host key scan failed: {exc}") from exc

    device.ssh_host_key_pending_type = key_type
    device.ssh_host_key_pending_fingerprint = fingerprint
    if device.ssh_host_key_status != "approved":
        device.ssh_host_key_status = "pending"
    await record_audit_log(
        db, actor=current_user, action="device.scan_host_key", target_type="device", target_id=device.id,
        details={"key_type": key_type, "fingerprint": fingerprint},
    )
    await db.commit()
    await db.refresh(device)
    return device


@router.post("/{device_id}/approve-host-key", response_model=DeviceResponse)
async def approve_device_host_key(
    device_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
    payload: HostKeyApproveRequest | None = None,
):
    """Approve a pending (or explicitly provided) SSH host key fingerprint for a device (Admin only)."""
    device = await db.scalar(select(Device).where(Device.id == device_id))
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")

    fp = (payload.fingerprint if payload and payload.fingerprint else device.ssh_host_key_pending_fingerprint)
    kt = (payload.key_type if payload and payload.key_type else device.ssh_host_key_pending_type)
    if not fp:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No pending host key fingerprint to approve; scan the device first or supply fingerprint",
        )

    device.ssh_host_key_fingerprint = fp
    device.ssh_host_key_type = kt or "ssh-rsa"
    device.ssh_host_key_status = "approved"
    device.ssh_host_key_pending_fingerprint = None
    device.ssh_host_key_pending_type = None
    await record_audit_log(
        db, actor=current_user, action="device.approve_host_key", target_type="device", target_id=device.id,
        details={"key_type": device.ssh_host_key_type, "fingerprint": fp},
    )
    await db.commit()
    await db.refresh(device)
    return device


@router.post("/{device_id}/approve-review", response_model=DeviceResponse)
async def approve_device_review(
    device_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Mark a 'needs_review' device as approved (Admin only)."""
    device = await db.scalar(select(Device).where(Device.id == device_id))
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    device.review_state = "approved"
    await record_audit_log(
        db, actor=current_user, action="device.approve_review", target_type="device", target_id=device.id,
        details={"hostname": device.hostname, "ip_address": device.ip_address},
    )
    await db.commit()
    await db.refresh(device)
    return device


@router.post("/{device_id}/accept-new-ip", response_model=DeviceResponse)
async def accept_device_new_ip(
    device_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Accept a pending IP change from LibreNMS sync, clear host key approval so a rescan is required."""
    device = await db.scalar(select(Device).where(Device.id == device_id))
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    if not device.pending_new_ip:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No pending new IP to accept")

    old_ip = device.ip_address
    new_ip = device.pending_new_ip
    device.ip_address = new_ip
    device.pending_new_ip = None
    device.rejected_sync_ip = None
    device.review_state = "approved"
    device.ssh_host_key_status = "unverified"
    device.ssh_host_key_fingerprint = None
    device.ssh_host_key_type = None
    device.ssh_host_key_pending_fingerprint = None
    device.ssh_host_key_pending_type = None
    await record_audit_log(
        db,
        actor=current_user,
        action="device.accept_new_ip",
        target_type="device",
        target_id=device.id,
        details={"hostname": device.hostname, "old_ip": old_ip, "new_ip": new_ip},
    )
    await db.commit()
    await db.refresh(device)
    return device


@router.post("/{device_id}/reject-new-ip", response_model=DeviceResponse)
async def reject_device_new_ip(
    device_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Reject a pending IP change from sync and remember it so sync does not re-flag the same IP."""
    device = await db.scalar(select(Device).where(Device.id == device_id))
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    if not device.pending_new_ip:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No pending new IP to reject")

    rejected_ip = device.pending_new_ip
    device.rejected_sync_ip = rejected_ip
    device.pending_new_ip = None
    device.review_state = "approved"
    await record_audit_log(
        db,
        actor=current_user,
        action="device.reject_new_ip",
        target_type="device",
        target_id=device.id,
        details={"hostname": device.hostname, "ip_address": device.ip_address, "rejected_ip": rejected_ip},
    )
    await db.commit()
    await db.refresh(device)
    return device


@router.post("/{device_id}/backup-now", status_code=status.HTTP_201_CREATED)
async def backup_device_now(
    device_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Read-only baseline configuration backup using pinned host-key verification (Admin & Engineer, audited)."""
    device = await db.scalar(
        select(Device)
        .options(selectinload(Device.credential), selectinload(Device.groups))
        .where(Device.id == device_id)
    )
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    if getattr(device, "review_state", "approved") == "needs_review":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Device is flagged 'needs_review' and requires admin approval before SSH backup",
        )

    credential = device.credential
    if credential is None:
        cidr_setting = await db.scalar(select(AppSetting).where(AppSetting.key == DEFAULT_CRED_CIDRS_KEY))
        eligible_cidrs = safe_json_loads(
            cidr_setting.value if cidr_setting else None, [], context=DEFAULT_CRED_CIDRS_KEY
        )
        is_eligible = (
            any(getattr(g, "is_default_cred_eligible", False) for g in (device.groups or []))
            or is_ip_in_cidrs(device.ip_address, eligible_cidrs)
        )
        if is_eligible:
            def_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "default_ssh_credential_id"))
            if def_setting and def_setting.value and def_setting.value.isdigit():
                credential = await db.scalar(select(Credential).where(Credential.id == int(def_setting.value)))

    if credential is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No SSH credential assigned and device is not eligible for default fallback",
        )
    allowed_vendors = getattr(credential, "allowed_vendors", None) or []
    if allowed_vendors and (device.vendor or "").lower() not in [str(v).lower() for v in allowed_vendors]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Credential '{credential.name}' is not allowed for vendor '{device.vendor}'",
        )

    try:
        config_text = await asyncio.to_thread(NetmikoDriver().backup_running_config, device, credential)
    except PermissionError as exc:
        await record_audit_log(
            db,
            actor=current_user,
            action="device.backup_now",
            target_type="device",
            target_id=device.id,
            outcome="failed",
            details={"hostname": device.hostname, "reason": str(exc)},
        )
        await db.commit()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    except Exception as exc:
        await record_audit_log(
            db,
            actor=current_user,
            action="device.backup_now",
            target_type="device",
            target_id=device.id,
            outcome="failed",
            details={"hostname": device.hostname, "reason": str(exc)},
        )
        await db.commit()
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Backup failed: {exc}") from exc

    backup = ConfigBackup(
        device_id=device.id,
        config_text=redact_config_secrets(config_text),
        raw_config_encrypted=encrypt_value(config_text),
        backup_type="manual_baseline",
        created_at=datetime.now(timezone.utc),
    )
    db.add(backup)
    await db.flush()
    await record_audit_log(
        db,
        actor=current_user,
        action="device.backup_now",
        target_type="device",
        target_id=device.id,
        outcome="success",
        details={"hostname": device.hostname, "backup_id": backup.id, "backup_type": backup.backup_type},
    )
    await db.commit()
    return {
        "device_id": device.id,
        "backup_id": backup.id,
        "backup_type": backup.backup_type,
        "created_at": backup.created_at,
    }


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_device(
    device_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Delete a device (Admin only)."""
    result = await db.execute(select(Device).where(Device.id == device_id))
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Device with ID {device_id} not found",
        )

    await db.delete(device)
    await db.flush()
    await db.commit()


@router.post("/sync")
async def trigger_device_sync(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Trigger device inventory sync from LibreNMS immediately."""
    try:
        service = DeviceSyncService()
        result = await service.sync_devices_async(db)
        return {
            "status": "success",
            "message": f"Device sync complete: {result.get('created', 0)} added, {result.get('updated', 0)} updated ({result.get('total_librenms', 0)} switches detected in LibreNMS)",
            "result": result,
        }
    except Exception as exc:
        # Fallback to Celery background task if direct HTTP call fails or as backup
        try:
            sync_devices_task.delay()
        except Exception:
            pass
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Device sync from LibreNMS failed: {exc}",
        )
