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
from app.models.config_job import ConfigBackup, ConfigJob, ConfigTemplate
from app.models.user import User, UserRole
from app.schemas.config_job import (
    ConfigBackupResponse,
    ConfigJobCreate,
    ConfigJobResponse,
)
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

    if not payload.template_id and not payload.raw_commands:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either template_id or raw_commands must be provided",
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

    job = ConfigJob(
        job_id=job_uuid,
        template_id=payload.template_id,
        raw_commands=payload.raw_commands,
        variables=payload.variables,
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
