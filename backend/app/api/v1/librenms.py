"""
LibreNMS Configuration & Integration API Endpoints.

Provides administrative controls for:
  - Viewing and updating LibreNMS API configuration
  - Testing real-time API connectivity and credentials
  - Triggering immediate device inventory synchronization
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, require_role
from app.config import get_settings
from app.models.device import Device
from app.models.setting import AppSetting
from app.models.user import User, UserRole
from app.services.device_sync import DeviceSyncService
from app.services.librenms import LibreNMSClient

router = APIRouter()


class LibreNMSConfigRequest(BaseModel):
    """Payload to update LibreNMS connection settings."""
    url: str = Field(..., max_length=255, description="Base URL of LibreNMS server (e.g. http://192.168.1.100:8000)")
    token: str | None = Field(None, max_length=255, description="API token. Leave empty/null to keep existing.")
    poll_interval_seconds: int = Field(60, ge=10, le=3600, description="Alert polling frequency in seconds")
    sync_interval_seconds: int = Field(300, ge=30, le=86400, description="Device sync interval in seconds")


class LibreNMSTestRequest(BaseModel):
    """Optional payload to test temporary credentials before saving."""
    url: str | None = None
    token: str | None = None


def mask_token(token: str | None) -> str:
    """Mask sensitive API token for public display."""
    if not token or len(token) < 8:
        return "********" if token else ""
    return f"{token[:4]}...{token[-4:]}"


@router.get("/config")
async def get_librenms_config(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
) -> dict[str, Any]:
    """Retrieve current LibreNMS settings and integration status (Admin only)."""
    settings = get_settings()

    # Check database overrides
    url_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "LIBRENMS_URL"))
    token_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "LIBRENMS_TOKEN"))
    poll_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "ALERT_POLL_INTERVAL_SECONDS"))
    sync_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "DEVICE_SYNC_INTERVAL_SECONDS"))

    effective_url = url_setting.value if url_setting and url_setting.value else settings.LIBRENMS_URL
    effective_token = token_setting.value if token_setting and token_setting.value else settings.LIBRENMS_TOKEN
    effective_poll = int(poll_setting.value) if poll_setting and poll_setting.value else settings.ALERT_POLL_INTERVAL_SECONDS
    effective_sync = int(sync_setting.value) if sync_setting and sync_setting.value else settings.DEVICE_SYNC_INTERVAL_SECONDS

    # Count total managed devices
    device_count = await db.scalar(select(func.count(Device.id))) or 0

    return {
        "url": effective_url,
        "token_masked": mask_token(effective_token),
        "is_configured": bool(effective_url and effective_token and effective_token != "your-librenms-api-token"),
        "poll_interval_seconds": effective_poll,
        "sync_interval_seconds": effective_sync,
        "managed_device_count": device_count,
    }


@router.put("/config")
async def update_librenms_config(
    payload: LibreNMSConfigRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
) -> dict[str, Any]:
    """Update runtime LibreNMS settings (Admin only)."""
    # 1. Update URL
    url_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "LIBRENMS_URL"))
    if not url_setting:
        url_setting = AppSetting(key="LIBRENMS_URL", description="LibreNMS Server Base URL")
        db.add(url_setting)
    url_setting.value = payload.url.rstrip("/")
    url_setting.updated_by_id = current_user.id

    # 2. Update Token if provided
    if payload.token and payload.token.strip():
        token_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "LIBRENMS_TOKEN"))
        if not token_setting:
            token_setting = AppSetting(key="LIBRENMS_TOKEN", description="LibreNMS API Token", is_secret=True)
            db.add(token_setting)
        token_setting.value = payload.token.strip()
        token_setting.updated_by_id = current_user.id

    # 3. Intervals
    poll_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "ALERT_POLL_INTERVAL_SECONDS"))
    if not poll_setting:
        poll_setting = AppSetting(key="ALERT_POLL_INTERVAL_SECONDS", description="Alert poll frequency (seconds)")
        db.add(poll_setting)
    poll_setting.value = str(payload.poll_interval_seconds)

    sync_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "DEVICE_SYNC_INTERVAL_SECONDS"))
    if not sync_setting:
        sync_setting = AppSetting(key="DEVICE_SYNC_INTERVAL_SECONDS", description="Device sync interval (seconds)")
        db.add(sync_setting)
    sync_setting.value = str(payload.sync_interval_seconds)

    await db.commit()
    return {"status": "success", "message": "LibreNMS settings successfully saved"}


@router.post("/test")
async def test_librenms_connection(
    payload: LibreNMSTestRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
) -> dict[str, Any]:
    """Test live connectivity to LibreNMS server with current or supplied parameters (Admin only)."""
    settings = get_settings()

    target_url = payload.url
    target_token = payload.token

    if not target_url:
        url_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "LIBRENMS_URL"))
        target_url = url_setting.value if url_setting and url_setting.value else settings.LIBRENMS_URL

    if not target_token:
        token_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "LIBRENMS_TOKEN"))
        target_token = token_setting.value if token_setting and token_setting.value else settings.LIBRENMS_TOKEN

    if not target_url or not target_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="LibreNMS Server URL and API Token are required to test connection",
        )

    client = LibreNMSClient(base_url=target_url, api_token=target_token)
    result = await client.test_connection()
    return result


@router.post("/sync")
async def trigger_librenms_sync(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
) -> dict[str, Any]:
    """Trigger manual network device synchronization from LibreNMS immediately (Admin only)."""
    try:
        service = DeviceSyncService()
        result = await service.sync_devices_async(db)
        return {"status": "success", "result": result}
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Device sync failed: {exc}",
        )
