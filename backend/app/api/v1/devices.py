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

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, require_role
from app.models.device import Credential, Device, DeviceGroup, device_group_members
from app.models.user import User, UserRole
from app.schemas.device import (
    BulkCredentialAssignRequest,
    DeviceCreate,
    DeviceGroupCreate,
    DeviceGroupResponse,
    DeviceResponse,
    DeviceUpdate,
)
from app.services.device_sync import DeviceSyncService
from app.tasks.device_tasks import sync_devices_task

router = APIRouter()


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
    """Create a new device grouping."""
    existing = await db.execute(select(DeviceGroup).where(DeviceGroup.name == payload.name))
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Device group '{payload.name}' already exists",
        )

    group = DeviceGroup(name=payload.name, description=payload.description)
    db.add(group)
    await db.flush()
    await db.commit()
    await db.refresh(group)
    return {
        "id": group.id,
        "name": group.name,
        "description": group.description,
        "created_at": group.created_at,
        "device_count": 0,
    }


# ── Devices CRUD ─────────────────────────────────────────────────
@router.get("", response_model=list[DeviceResponse])
async def list_devices(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    search: str | None = Query(None, description="Search hostname or IP address"),
    vendor: str | None = Query(None, description="Filter by vendor driver (cisco_ios, arista_eos)"),
    status: str | None = Query(None, description="Filter by status (active, down, maintenance)"),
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
    """Add a new network device manually."""
    device = Device(
        hostname=payload.hostname,
        ip_address=payload.ip_address,
        vendor=payload.vendor,
        hardware=payload.hardware,
        os_version=payload.os_version,
        location=payload.location,
        status=payload.status,
        site_id=payload.site_id,
        credential_id=payload.credential_id,
        librenms_id=payload.librenms_id,
    )
    db.add(device)
    await db.flush()
    await db.commit()
    await db.refresh(device)
    return device


@router.post("/bulk-assign-credential")
async def bulk_assign_credential(
    payload: BulkCredentialAssignRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Assign (or clear) an SSH credential across multiple devices at once."""
    if payload.credential_id is not None:
        cred = await db.scalar(select(Credential).where(Credential.id == payload.credential_id))
        if not cred:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Credential not found")

    stmt = (
        update(Device)
        .where(Device.id.in_(payload.device_ids))
        .values(credential_id=payload.credential_id)
    )
    result = await db.execute(stmt)
    await db.commit()
    return {"updated": result.rowcount or 0, "credential_id": payload.credential_id}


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


@router.put("/{device_id}", response_model=DeviceResponse)
async def update_device(
    device_id: int,
    payload: DeviceUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Update device properties."""
    result = await db.execute(select(Device).where(Device.id == device_id))
    device = result.scalar_one_or_none()
    if not device:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Device with ID {device_id} not found",
        )

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(device, field, value)

    await db.flush()
    await db.commit()
    await db.refresh(device)
    return device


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
