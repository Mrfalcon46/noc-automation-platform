"""
Config Jobs & Backups REST API Endpoints.

  POST /api/v1/config-jobs                     → Submit a batch or single configuration push job
  GET  /api/v1/config-jobs                     → List jobs with status filtering
  GET  /api/v1/config-jobs/{job_id}            → Get job progress and per-device results
  GET  /api/v1/config-jobs/backups/{backup_id} → Get full running-config snapshot text (Contract C10)
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, get_db, require_role
from app.models.config_job import ConfigBackup, ConfigJob, ConfigResult, ConfigTemplate
from app.models.device import Credential, Device
from app.models.user import User, UserRole
from app.schemas.config_job import (
    ConfigBackupResponse,
    ConfigDiffPreviewRequest,
    ConfigDiffPreviewResponse,
    ConfigJobCreate,
    ConfigJobResponse,
    ConfigRollbackResponse,
)
from app.services.template_engine import TemplateEngine, render_guided_commands
from app.tasks.config_tasks import execute_config_job_task

router = APIRouter()


@router.get("", response_model=list[ConfigJobResponse])
async def list_config_jobs(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    status: str | None = Query(None, description="Filter by status (pending, running, completed, failed)"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
):
    """List configuration push jobs with eager-loaded results."""
    query = (
        select(ConfigJob)
        .options(selectinload(ConfigJob.results))
        .order_by(ConfigJob.created_at.desc())
    )
    if status:
        query = query.where(ConfigJob.status == status)

    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    return result.scalars().all()


@router.post("", response_model=ConfigJobResponse, status_code=status.HTTP_202_ACCEPTED)
async def submit_config_job(
    payload: ConfigJobCreate,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """
    Submit a configuration push job to the Celery `config` queue.
    Supports either Jinja2 template rendering with variables or raw command blocks.
    """
    if not payload.device_ids:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one target device ID must be specified",
        )

    if not payload.template_id and not payload.raw_commands and not payload.guided_feature:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either template_id, raw_commands, or guided_feature must be provided",
        )

    # Verify template exists if supplied
    if payload.template_id:
        tmpl = await db.scalar(select(ConfigTemplate).where(ConfigTemplate.id == payload.template_id))
        if not tmpl:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Template with ID {payload.template_id} not found",
            )

    job_uuid = str(uuid.uuid4())

    merged_vars = dict(payload.variables or {})
    if payload.stop_on_failure:
        merged_vars["_stop_on_failure"] = True
    if payload.credential_id is not None:
        cred = await db.scalar(select(Credential).where(Credential.id == payload.credential_id))
        if not cred:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Credential with ID {payload.credential_id} not found",
            )
        merged_vars["_credential_id"] = payload.credential_id
    if payload.guided_feature:
        merged_vars["_guided_feature"] = payload.guided_feature
        merged_vars["_guided_params"] = payload.guided_params or {}

    job = ConfigJob(
        job_id=job_uuid,
        template_id=payload.template_id,
        raw_commands=payload.raw_commands,
        variables=merged_vars,
        status="pending",
        total_devices=len(payload.device_ids),
        created_by_id=current_user.id,
    )
    db.add(job)
    await db.flush()
    await db.commit()

    # Dispatch to Celery `config` queue after transaction commits
    execute_config_job_task.delay(job_uuid, payload.device_ids)

    reloaded = await db.execute(
        select(ConfigJob).options(selectinload(ConfigJob.results)).where(ConfigJob.id == job.id)
    )
    return reloaded.scalar_one()


@router.get("/{job_id_or_uuid}", response_model=ConfigJobResponse)
async def get_config_job(
    job_id_or_uuid: str,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Get configuration job status, progress counters, and device results."""
    query = (
        select(ConfigJob)
        .options(selectinload(ConfigJob.results))
        .where(
            (ConfigJob.job_id == job_id_or_uuid) | (ConfigJob.id == int(job_id_or_uuid) if job_id_or_uuid.isdigit() else False)
        )
    )
    result = await db.execute(query)
    job = result.scalar_one_or_none()

    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Config job '{job_id_or_uuid}' not found",
        )
    return job


# ── Backups & Diff Inspection (Contract C10) ─────────────────────
@router.get("/backups/{backup_id}", response_model=ConfigBackupResponse)
async def get_config_backup(
    backup_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Retrieve full switch running-configuration text snapshot."""
    backup = await db.scalar(select(ConfigBackup).where(ConfigBackup.id == backup_id))
    if not backup:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Backup snapshot not found")
    return backup


@router.get("/devices/{device_id}/backups", response_model=list[ConfigBackupResponse])
async def list_device_backups(
    device_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    limit: int = Query(20, ge=1, le=100),
):
    """List historical running-config backups for a specific switch."""
    query = (
        select(ConfigBackup)
        .where(ConfigBackup.device_id == device_id)
        .order_by(ConfigBackup.created_at.desc())
        .limit(limit)
    )
    result = await db.execute(query)
    return result.scalars().all()


def _build_rollback_commands(backup_text: str, vendor: str, pushed_config: str = "") -> str:
    """Filter non-CLI headers/separators from backup text and restore shut interfaces."""
    skip_prefixes = ("#", "!", "return", "sysversion", "building configuration", "current configuration", "last configuration")
    cleaned = [
        line for line in (backup_text or "").splitlines()
        if line.strip() and not line.strip().lower().startswith(skip_prefixes)
    ]

    # If the original job shut down an interface, explicitly re-enable it on rollback
    # since running-config omits default 'undo shutdown' / 'no shutdown'.
    is_huawei = (vendor or "").lower() in ("huawei_vrp", "huawei", "hp_comware")
    current_iface = None
    for raw_line in (pushed_config or "").splitlines():
        s = raw_line.strip()
        if s.lower().startswith("interface "):
            current_iface = s
        elif s.lower() == "shutdown" and current_iface:
            cleaned.extend([
                current_iface,
                " undo shutdown" if is_huawei else " no shutdown",
                " quit" if is_huawei else " exit",
            ])
            current_iface = None
    return "\n".join(cleaned)


@router.post("/backups/{backup_id}/rollback", response_model=ConfigRollbackResponse, status_code=status.HTTP_202_ACCEPTED)
async def rollback_from_backup(
    backup_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """
    1-Click Automated Rollback (Contract C10).
    Re-applies the pre-change running-config snapshot back to the switch via Celery.
    """
    backup = await db.scalar(select(ConfigBackup).where(ConfigBackup.id == backup_id))
    if not backup:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Backup snapshot not found")

    device = await db.scalar(select(Device).where(Device.id == backup.device_id))
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Target device {backup.device_id} not found")

    pushed_config = ""
    if backup.job_id:
        orig_res = await db.scalar(
            select(ConfigResult).where(ConfigResult.job_id == backup.job_id, ConfigResult.device_id == device.id)
        )
        if orig_res and orig_res.rendered_config:
            pushed_config = orig_res.rendered_config

    rollback_commands = _build_rollback_commands(backup.config_text, device.vendor, pushed_config)

    job_uuid = str(uuid.uuid4())
    rollback_job = ConfigJob(
        job_id=job_uuid,
        template_id=None,
        raw_commands=rollback_commands,
        variables={"_is_rollback": True, "_source_backup_id": backup.id},
        status="pending",
        total_devices=1,
        created_by_id=current_user.id,
    )
    db.add(rollback_job)
    await db.commit()

    execute_config_job_task.delay(job_uuid, [device.id])

    return ConfigRollbackResponse(
        message=f"Rollback job dispatched for {device.hostname} restoring backup #{backup.id}",
        rollback_job_id=job_uuid,
        target_device_id=device.id,
        backup_id=backup.id,
    )


@router.post("/preview-diff", response_model=ConfigDiffPreviewResponse)
async def preview_config_diff(
    payload: ConfigDiffPreviewRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
):
    """
    Generate unified visual diff between switch's latest baseline snapshot and candidate config.
    """
    device = await db.scalar(select(Device).where(Device.id == payload.device_id))
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target device not found")

    template_engine = TemplateEngine()
    candidate_config = ""
    if payload.template_id:
        tmpl = await db.scalar(select(ConfigTemplate).where(ConfigTemplate.id == payload.template_id))
        if not tmpl:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
        try:
            candidate_config = template_engine.render(tmpl.content, payload.variables)
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Template render error: {exc}")
    else:
        if payload.guided_feature and payload.guided_params is not None:
            candidate_config = render_guided_commands(device.vendor, payload.guided_feature, payload.guided_params).strip() + "\n"
        else:
            candidate_config = (payload.raw_commands or "").strip() + "\n"

    # Find latest backup baseline for comparison
    latest_backup = await db.scalar(
        select(ConfigBackup)
        .where(ConfigBackup.device_id == device.id)
        .order_by(ConfigBackup.created_at.desc())
        .limit(1)
    )

    baseline_source = "latest_backup" if latest_backup else "clean_baseline"
    baseline_text = latest_backup.config_text if latest_backup else f"! No previous snapshot found for {device.hostname}\n"

    diff = TemplateEngine.generate_diff(
        baseline_config=baseline_text,
        candidate_config=candidate_config,
        from_file=f"{device.hostname} (current running-config)",
        to_file=f"{device.hostname} (candidate config)",
    )

    return ConfigDiffPreviewResponse(
        device_id=device.id,
        hostname=device.hostname,
        baseline_source=baseline_source,
        candidate_config=candidate_config,
        diff=diff,
    )
