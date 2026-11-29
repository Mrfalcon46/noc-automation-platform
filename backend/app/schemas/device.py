"""
Device, DeviceGroup, and Credential Pydantic Schemas.
"""

from datetime import datetime

from pydantic import BaseModel, Field


# ── Credential Schemas ───────────────────────────────────────────
class CredentialBase(BaseModel):
    name: str = Field(..., max_length=100)
    username: str = Field(..., max_length=100)
    allowed_vendors: list[str] | None = None


class CredentialCreate(CredentialBase):
    password: str
    enable_secret: str | None = None


class CredentialUpdate(BaseModel):
    name: str | None = Field(None, max_length=100)
    username: str | None = Field(None, max_length=100)
    password: str | None = None
    enable_secret: str | None = None
    allowed_vendors: list[str] | None = None


class CredentialResponse(CredentialBase):
    id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class CredentialEngineerResponse(BaseModel):
    """Non-admin credential view: hides username and secrets."""

    id: int
    name: str
    allowed_vendors: list[str] | None = None

    model_config = {"from_attributes": True}


# ── DeviceGroup Schemas ──────────────────────────────────────────
class DeviceGroupBase(BaseModel):
    name: str = Field(..., max_length=100)
    description: str | None = Field(None, max_length=255)
    is_default_cred_eligible: bool = False


class DeviceGroupCreate(DeviceGroupBase):
    pass


class DeviceGroupUpdate(BaseModel):
    name: str | None = Field(None, max_length=100)
    description: str | None = Field(None, max_length=255)
    is_default_cred_eligible: bool | None = None


class DeviceGroupResponse(DeviceGroupBase):
    id: int
    created_at: datetime
    device_count: int | None = 0

    model_config = {"from_attributes": True}


# ── Device Schemas ───────────────────────────────────────────────
class DeviceBase(BaseModel):
    hostname: str = Field(..., max_length=255)
    ip_address: str = Field(..., max_length=45)
    vendor: str = Field("cisco_ios", max_length=50)
    hardware: str | None = Field(None, max_length=100)
    os_version: str | None = Field(None, max_length=100)
    location: str | None = Field(None, max_length=255)
    status: str = Field("active", max_length=30)
    site_id: int | None = None
    credential_id: int | None = None


class DeviceCreate(DeviceBase):
    librenms_id: int | None = None


class DeviceUpdate(BaseModel):
    hostname: str | None = Field(None, max_length=255)
    ip_address: str | None = Field(None, max_length=45)
    vendor: str | None = Field(None, max_length=50)
    hardware: str | None = Field(None, max_length=100)
    os_version: str | None = Field(None, max_length=100)
    location: str | None = Field(None, max_length=255)
    status: str | None = Field(None, max_length=30)
    review_state: str | None = Field(None, max_length=30)
    site_id: int | None = None
    credential_id: int | None = None


class DeviceResponse(DeviceBase):
    id: int
    librenms_id: int | None = None
    review_state: str = "approved"
    pending_new_ip: str | None = None
    rejected_sync_ip: str | None = None
    ssh_host_key_fingerprint: str | None = None
    ssh_host_key_type: str | None = None
    ssh_host_key_status: str = "unverified"
    ssh_host_key_pending_fingerprint: str | None = None
    ssh_host_key_pending_type: str | None = None
    last_seen_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class BulkCredentialAssignRequest(BaseModel):
    device_ids: list[int] = Field(..., min_length=1)
    credential_id: int | None = None
    dry_run: bool = False
    confirm: bool = False


class DefaultCredentialRequest(BaseModel):
    credential_id: int | None = None
