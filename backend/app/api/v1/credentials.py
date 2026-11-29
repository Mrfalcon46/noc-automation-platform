"""
Credential Vault REST API — Admin only (H-5).

  GET    /api/v1/credentials        → List credential names (no secrets)
  POST   /api/v1/credentials        → Create credential (password encrypted at rest)
  GET    /api/v1/credentials/{id}   → Get credential metadata (no secrets)
  PUT    /api/v1/credentials/{id}   → Update credential / rotate secrets
  DELETE /api/v1/credentials/{id}   → Delete credential (Admin only)

Secrets (password / enable secret) are AES-128 Fernet-encrypted before storage
and are NEVER returned by any response schema.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, require_role
from app.core.encryption import encrypt_value
from app.models.device import Credential, Device
from app.models.setting import AppSetting
from app.models.user import User, UserRole
from app.schemas.device import (
    CredentialCreate,
    CredentialEngineerResponse,
    CredentialResponse,
    CredentialUpdate,
    DefaultCredentialRequest,
)
from app.services.audit_service import record_audit_log

router = APIRouter()

DEFAULT_SSH_CREDENTIAL_KEY = "default_ssh_credential_id"


@router.get("", response_model=list[CredentialResponse] | list[CredentialEngineerResponse])
async def list_credentials(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """List credential vault entries. Engineers see id, name, and allowed_vendors only (no username)."""
    result = await db.execute(select(Credential).order_by(Credential.name.asc()))
    creds = result.scalars().all()
    if current_user.role != UserRole.ADMIN:
        return [CredentialEngineerResponse.model_validate(c) for c in creds]
    return creds


@router.get("/default")
async def get_default_credential(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Get the global default fallback SSH credential ID (Admin and Engineer only)."""
    setting = await db.scalar(select(AppSetting).where(AppSetting.key == DEFAULT_SSH_CREDENTIAL_KEY))
    cred_id = int(setting.value) if setting and setting.value and setting.value.isdigit() else None
    return {"credential_id": cred_id}


@router.put("/default")
async def set_default_credential(
    payload: DefaultCredentialRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Set or clear the global default fallback SSH credential ID (Admin only, audited)."""
    if payload.credential_id is not None:
        cred = await db.scalar(select(Credential).where(Credential.id == payload.credential_id))
        if not cred:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Credential not found")

    setting = await db.scalar(select(AppSetting).where(AppSetting.key == DEFAULT_SSH_CREDENTIAL_KEY))
    old_cred_id = int(setting.value) if setting and setting.value and setting.value.isdigit() else None
    val_str = str(payload.credential_id) if payload.credential_id is not None else ""
    if setting:
        setting.value = val_str
        setting.updated_by_id = current_user.id
    else:
        setting = AppSetting(
            key=DEFAULT_SSH_CREDENTIAL_KEY,
            value=val_str,
            description="Default fallback SSH credential for eligible unassigned devices",
            is_secret=False,
            updated_by_id=current_user.id,
        )
        db.add(setting)

    await record_audit_log(
        db,
        actor=current_user,
        action="credential.set_default",
        target_type="app_setting",
        target_id=DEFAULT_SSH_CREDENTIAL_KEY,
        details={"old_credential_id": old_cred_id, "new_credential_id": payload.credential_id},
    )
    await db.flush()
    await db.commit()
    return {"credential_id": payload.credential_id}


@router.post("", response_model=CredentialResponse, status_code=status.HTTP_201_CREATED)
async def create_credential(
    payload: CredentialCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Create a new credential entry with secrets encrypted at rest."""
    existing = await db.scalar(select(Credential).where(Credential.name == payload.name))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Credential '{payload.name}' already exists",
        )

    credential = Credential(
        name=payload.name,
        username=payload.username,
        encrypted_password=encrypt_value(payload.password),
        encrypted_enable_secret=encrypt_value(payload.enable_secret) if payload.enable_secret else None,
        allowed_vendors=payload.allowed_vendors,
    )
    db.add(credential)
    await db.flush()
    await record_audit_log(
        db,
        actor=current_user,
        action="credential.create",
        target_type="credential",
        target_id=credential.id,
        details={"name": credential.name, "username": credential.username, "allowed_vendors": credential.allowed_vendors},
    )
    await db.commit()
    await db.refresh(credential)
    return credential


@router.get("/{credential_id}", response_model=CredentialResponse)
async def get_credential(
    credential_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Get credential metadata by ID (decrypted secrets never returned)."""
    credential = await db.scalar(select(Credential).where(Credential.id == credential_id))
    if not credential:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Credential not found")
    return credential


@router.put("/{credential_id}", response_model=CredentialResponse)
async def update_credential(
    credential_id: int,
    payload: CredentialUpdate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Update a credential — provided secrets are re-encrypted and rotated."""
    credential = await db.scalar(select(Credential).where(Credential.id == credential_id))
    if not credential:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Credential not found")

    updates = payload.model_dump(exclude_unset=True)
    if "name" in updates:
        credential.name = updates["name"]
    if "username" in updates:
        credential.username = updates["username"]
    if "password" in updates:
        credential.encrypted_password = encrypt_value(updates["password"])
    if "enable_secret" in updates:
        credential.encrypted_enable_secret = encrypt_value(updates["enable_secret"]) if updates["enable_secret"] else None
    if "allowed_vendors" in updates:
        credential.allowed_vendors = updates["allowed_vendors"]

    await db.flush()
    await record_audit_log(
        db,
        actor=current_user,
        action="credential.update",
        target_type="credential",
        target_id=credential.id,
        details={"name": credential.name, "updated_fields": [k for k in updates if "password" not in k and "secret" not in k]},
    )
    await db.commit()
    await db.refresh(credential)
    return credential


@router.delete("/{credential_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_credential(
    credential_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
    force: bool = Query(False, description="Force delete and detach from referencing devices"),
):
    """Delete a credential from the vault (409 if devices reference it unless force=true)."""
    credential = await db.scalar(select(Credential).where(Credential.id == credential_id))
    if not credential:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Credential not found")

    ref_devices = (
        await db.execute(select(Device).where(Device.credential_id == credential_id))
    ).scalars().all()
    if ref_devices and not force:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Credential is referenced by {len(ref_devices)} device(s). Pass force=true to detach and delete.",
        )

    for dev in ref_devices:
        dev.credential_id = None

    await record_audit_log(
        db,
        actor=current_user,
        action="credential.delete",
        target_type="credential",
        target_id=credential.id,
        details={"name": credential.name, "force": force, "detached_device_count": len(ref_devices)},
    )
    await db.delete(credential)
    await db.flush()
    await db.commit()
