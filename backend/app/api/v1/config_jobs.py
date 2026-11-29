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
from pydantic import ValidationError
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
    validate_guided_params,
)
from app.services.audit_service import record_audit_log
from app.services.command_guardrails import validate_commands
from app.services.template_engine import (
    TemplateEngine,
    render_guided_commands,
    verify_interface_exists_in_backup,
)
from app.tasks.config_tasks import execute_config_job_task

router = APIRouter()


def _classify_job_type(job: ConfigJob) -> str:
    """Derive a human-readable job type label (Port Shutdown, VLAN, Rollback, etc.)."""
    vars_dict = job.variables or {}
    if vars_dict.get("_is_rollback"):
        return "1-Click Rollback"
    feat = vars_dict.get("_guided_feature")
    params = vars_dict.get("_guided_params") or {}
    if feat == "interface":
        return "Port Shutdown" if params.get("admin_state") == "shutdown" else "Port Unshut / Config"
    if feat == "vlan":
        return f"VLAN {params.get('vlan_id', '')}".strip()
    if feat == "route":
        return "Static Route"
    if feat == "acl":
        return "ACL Security Rule"
    if feat == "services":
        return "NTP / DNS / Syslog"
    if feat == "hostname":
        return "Hostname & Banner"
    if job.template:
        return f"Template: {job.template.name}"
    raw = (job.raw_commands or "").lower()
    if "shutdown" in raw:
        return "Port Unshut / Enable" if ("undo shutdown" in raw or "no shutdown" in raw) else "Port Shutdown"
    if "vlan " in raw:
        return "VLAN Provisioning"
    if "ip route" in raw:
        return "Static Route"
    if "sysname " in raw or "hostname " in raw:
        return "Hostname Change"
    return "Custom CLI"


@router.get("", response_model=list[ConfigJobResponse])
async def list_config_jobs(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
    status: str | None = Query(None, description="Filter by status (pending, running, completed, failed)"),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
):
    """List configuration push jobs with operator, switch, and job-type metadata."""
    query = (
        select(ConfigJob)
        .options(
            selectinload(ConfigJob.results),
            selectinload(ConfigJob.created_by),
            selectinload(ConfigJob.template),
        )
        .order_by(ConfigJob.created_at.desc())
    )
    if status:
        query = query.where(ConfigJob.status == status)

    query = query.offset(skip).limit(limit)
    result = await db.execute(query)
    jobs = result.scalars().all()

    # Batch-resolve target device hostnames/IPs
    dev_ids = {r.device_id for j in jobs for r in (j.results or []) if r.device_id}
    dev_map: dict[int, str] = {}
    if dev_ids:
        devs_res = await db.execute(select(Device).where(Device.id.in_(dev_ids)))
        for d in devs_res.scalars().all():
            dev_map[d.id] = f"{d.hostname} ({d.ip_address})" if d.hostname != d.ip_address else d.ip_address

    enriched = []
    for j in jobs:
        item = ConfigJobResponse.model_validate(j)
        if j.created_by:
            item.created_by_name = j.created_by.full_name
            item.created_by_email = j.created_by.email
        item.job_type_label = _classify_job_type(j)
        item.target_devices = [dev_map.get(r.device_id, f"Device #{r.device_id}") for r in (j.results or [])]
        enriched.append(item)
    return enriched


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

    if payload.raw_commands and payload.guided_feature:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Cannot supply both raw_commands and guided_feature in the same request",
        )

    if payload.raw_commands:
        try:
            validate_commands(payload.raw_commands)
        except ValueError as exc:
            await record_audit_log(
                db,
                actor=current_user,
                action="config_job.guardrail_blocked",
                target_type="config_job",
                outcome="denied",
                details={"reason": str(exc), "device_ids": payload.device_ids},
            )
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc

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

    # Reject reserved internal variable keys starting with "_" (e.g. _credential_id, _stop_on_failure)
    # and recursively validate template variable types and control characters
    user_vars = dict(payload.variables or {})
    try:
        TemplateEngine.validate_variables_recursive(user_vars)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    # Admin-only skip_interface_check flag
    if payload.skip_interface_check:
        if current_user.role != UserRole.ADMIN:
            await record_audit_log(
                db,
                actor=current_user,
                action="config_job.skip_interface_check",
                target_type="config_job",
                outcome="denied",
                details={"device_ids": payload.device_ids, "guided_feature": payload.guided_feature},
            )
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only administrators may skip interface existence checks",
            )
        await record_audit_log(
            db,
            actor=current_user,
            action="config_job.skip_interface_check",
            target_type="config_job",
            outcome="success",
            details={"device_ids": payload.device_ids, "guided_feature": payload.guided_feature},
        )

    # N1a: Only ADMIN may supply a per-job credential_id override
    if payload.credential_id is not None and current_user.role != UserRole.ADMIN:
        await record_audit_log(
            db,
            actor=current_user,
            action="config_job.credential_override",
            target_type="config_job",
            outcome="denied",
            details={"credential_id": payload.credential_id, "device_ids": payload.device_ids},
        )
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators may use a per-job credential override",
        )

    job_uuid = str(uuid.uuid4())

    merged_vars = dict(user_vars)
    if payload.stop_on_failure:
        merged_vars["_stop_on_failure"] = True
    if payload.credential_id is not None:
        cred = await db.scalar(select(Credential).where(Credential.id == payload.credential_id))
        if not cred:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Credential with ID {payload.credential_id} not found",
            )
    if payload.guided_feature:
        try:
            validated_model = validate_guided_params(payload.guided_feature, payload.guided_params)
            target_devs = (
                await db.execute(select(Device).where(Device.id.in_(payload.device_ids)))
            ).scalars().all()
            target_iface = getattr(validated_model, "port", None) or getattr(validated_model, "interface_name", None)
            for dev in target_devs:
                render_guided_commands(dev.vendor, payload.guided_feature, payload.guided_params or {})
                if target_iface and not payload.skip_interface_check:
                    latest_bk = await db.scalar(
                        select(ConfigBackup)
                        .where(ConfigBackup.device_id == dev.id)
                        .order_by(ConfigBackup.created_at.desc())
                        .limit(1)
                    )
                    if not latest_bk:
                        raise ValueError(
                            f"Device '{dev.hostname}' has no configuration backup to verify interface '{target_iface}'. "
                            "Run a backup first or have an admin pass skip_interface_check=true."
                        )
                    verify_interface_exists_in_backup(target_iface, latest_bk.config_text)
        except (ValidationError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Guided Builder validation failed: {exc}",
            ) from exc
        merged_vars["_guided_feature"] = payload.guided_feature
        merged_vars["_guided_params"] = validated_model.model_dump(mode="json")
        if payload.skip_interface_check:
            merged_vars["_skip_interface_check"] = True

    job = ConfigJob(
        job_id=job_uuid,
        template_id=payload.template_id,
        raw_commands=payload.raw_commands,
        variables=merged_vars,
        status="pending",
        total_devices=len(payload.device_ids),
        created_by_id=current_user.id,
        credential_id=payload.credential_id,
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


def _negate_line(line: str, is_huawei: bool, is_juniper: bool) -> str | None:
    """Return the vendor-native negation of a single configuration command (skipping sensitive access lines)."""
    s = line.strip()
    sl = s.lower()
    if not s or sl in ("quit", "exit", "return", "commit", "#", "!"):
        return None
    if sl.startswith(("username ", "enable secret", "aaa ", "line vty", "ip ssh", "ssh ")):
        return None
    if is_juniper:
        if s.startswith("set "):
            return "delete " + s[4:]
        if s.startswith("delete "):
            return "set " + s[7:]
        return None
    if is_huawei:
        if s.lower().startswith("undo "):
            return s[5:].strip()
        return f"undo {s}"
    if s.lower().startswith("no "):
        return s[3:].strip()
    return f"no {s}"


def _extract_block_from_backup(backup_text: str, header_prefix: str) -> list[str]:
    """Extract a configuration block (e.g. 'interface GE0/0/1' or 'vlan 143') from backup text."""
    lines = (backup_text or "").splitlines()
    block: list[str] = []
    in_block = False
    target = header_prefix.strip().lower()
    for line in lines:
        stripped = line.strip()
        if not in_block:
            if stripped.lower() == target:
                in_block = True
                block.append(stripped)
        else:
            if not stripped or stripped in ("#", "!") or (not line.startswith((" ", "\t")) and stripped.lower() not in ("quit", "exit")):
                break
            if stripped.lower() not in ("quit", "exit"):
                block.append(f" {stripped}")
    return block


def _build_rollback_commands(backup_text: str, vendor: str, pushed_config: str = "") -> str:
    """
    Build surgical, vendor-native rollback commands for ANY pushed configuration:
      - Restores previous values (sysname/hostname, interface block, VLAN) from backup_text.
      - Negates newly added commands (VLANs, routes, ACLs, NTP/DNS/syslog, shutdown, etc.).
      - Falls back to sanitized backup_text when no original job commands exist.
    """
    v = (vendor or "").lower().strip()
    is_juniper = v in ("juniper_junos", "juniper")
    is_huawei = v in ("huawei_vrp", "huawei", "hp_comware")
    exit_cmd = " quit" if is_huawei else " exit"
    backup_lines_lower = {ln.strip().lower() for ln in (backup_text or "").splitlines() if ln.strip()}

    # If we know the exact commands pushed by the job, generate a surgical rollback
    if pushed_config and pushed_config.strip():
        rollback: list[str] = []
        current_ctx: str | None = None
        ctx_cmds: list[str] = []

        def flush_ctx():
            nonlocal current_ctx, ctx_cmds
            if not current_ctx:
                return
            existed_in_backup = current_ctx.lower() in backup_lines_lower
            if current_ctx.lower().startswith("vlan ") and not existed_in_backup:
                neg = _negate_line(current_ctx, is_huawei, is_juniper)
                if neg:
                    rollback.append(neg)
            elif current_ctx.lower().startswith("acl ") and not existed_in_backup:
                neg = _negate_line(current_ctx, is_huawei, is_juniper)
                if neg:
                    rollback.append(neg)
            else:
                # Restore previous block settings if present, and negate newly pushed subcommands
                prev_block = _extract_block_from_backup(backup_text, current_ctx)
                prev_lower = {b.strip().lower() for b in prev_block}
                block_out: list[str] = [current_ctx]
                for sub in ctx_cmds:
                    sl = sub.strip().lower()
                    if sl not in prev_lower:
                        neg = _negate_line(sub, is_huawei, is_juniper)
                        if neg:
                            block_out.append(f" {neg}")
                for prev_line in prev_block[1:]:
                    if prev_line.strip().lower() not in {x.strip().lower() for x in block_out}:
                        block_out.append(prev_line)
                if len(block_out) > 1:
                    block_out.append(exit_cmd)
                    rollback.extend(block_out)
            current_ctx = None
            ctx_cmds = []

        for raw in pushed_config.splitlines():
            s = raw.strip()
            if not s:
                continue
            sl = s.lower()
            if sl in ("quit", "exit"):
                flush_ctx()
                continue
            if sl.startswith(("interface ", "vlan ", "acl ", "ip access-list ")):
                flush_ctx()
                current_ctx = s
                continue
            if current_ctx:
                ctx_cmds.append(s)
            elif sl.startswith(("sysname ", "hostname ")):
                prefix = "sysname " if is_huawei else "hostname "
                prev = next((ln.strip() for ln in (backup_text or "").splitlines() if ln.strip().lower().startswith(prefix)), None)
                if prev:
                    rollback.append(prev)
            elif sl not in backup_lines_lower:
                neg = _negate_line(s, is_huawei, is_juniper)
                if neg:
                    rollback.append(neg)

        flush_ctx()
        if rollback:
            rendered_rollback = "\n".join(rollback)
            validate_commands(rendered_rollback)
            return rendered_rollback

    raise ValueError(
        "Cannot generate safe surgical rollback: no pushed_config recorded or no reversible commands found"
    )


@router.post("/backups/{backup_id}/rollback", response_model=ConfigRollbackResponse, status_code=status.HTTP_202_ACCEPTED)
async def rollback_from_backup(
    backup_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """
    1-Click Automated Rollback (Contract C10).
    Generates validated surgical rollback commands and dispatches via Celery.
    """
    backup = await db.scalar(select(ConfigBackup).where(ConfigBackup.id == backup_id))
    if not backup:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Backup snapshot not found")

    device = await db.scalar(select(Device).where(Device.id == backup.device_id))
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Target device {backup.device_id} not found")
    if getattr(device, "review_state", "approved") == "needs_review":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Device is flagged 'needs_review' and requires admin approval before rollback",
        )

    pushed_config = ""
    if backup.job_id:
        orig_res = await db.scalar(
            select(ConfigResult).where(ConfigResult.job_id == backup.job_id, ConfigResult.device_id == device.id)
        )
        if orig_res and orig_res.rendered_config:
            pushed_config = orig_res.rendered_config

    try:
        rollback_commands = _build_rollback_commands(backup.config_text, device.vendor, pushed_config)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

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
    await db.flush()
    await record_audit_log(
        db,
        actor=current_user,
        action="config_job.rollback",
        target_type="device",
        target_id=device.id,
        details={"backup_id": backup.id, "rollback_job_id": job_uuid},
    )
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
    try:
        TemplateEngine.validate_variables_recursive(payload.variables or {})
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    if payload.raw_commands and payload.guided_feature:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Cannot supply both raw_commands and guided_feature in the same request",
        )

    if payload.raw_commands:
        try:
            validate_commands(payload.raw_commands)
        except ValueError as exc:
            await record_audit_log(
                db,
                actor=current_user,
                action="config_job.guardrail_blocked",
                target_type="config_job_preview",
                target_id=payload.device_id,
                outcome="denied",
                details={"reason": str(exc)},
            )
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=str(exc),
            ) from exc
    if payload.skip_interface_check:
        if current_user.role != UserRole.ADMIN:
            await record_audit_log(
                db,
                actor=current_user,
                action="config_job.skip_interface_check",
                target_type="config_job_preview",
                target_id=payload.device_id,
                outcome="denied",
                details={"guided_feature": payload.guided_feature},
            )
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only administrators may skip interface existence checks",
            )
        await record_audit_log(
            db,
            actor=current_user,
            action="config_job.skip_interface_check",
            target_type="config_job_preview",
            target_id=payload.device_id,
            outcome="success",
            details={"guided_feature": payload.guided_feature},
        )
        await db.commit()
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
        if payload.guided_feature:
            try:
                validated_model = validate_guided_params(payload.guided_feature, payload.guided_params)
                candidate_config = (
                    render_guided_commands(device.vendor, payload.guided_feature, validated_model.model_dump(mode="json")).strip()
                    + "\n"
                )
            except (ValidationError, ValueError) as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Guided Builder validation failed: {exc}",
                ) from exc
        else:
            candidate_config = (payload.raw_commands or "").strip() + "\n"
            try:
                validate_commands(candidate_config)
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=str(exc),
                ) from exc

    # Find latest backup baseline for comparison
    latest_backup = await db.scalar(
        select(ConfigBackup)
        .where(ConfigBackup.device_id == device.id)
        .order_by(ConfigBackup.created_at.desc())
        .limit(1)
    )

    if payload.guided_feature and not payload.skip_interface_check:
        target_iface = getattr(validated_model, "port", None) or getattr(validated_model, "interface_name", None)
        if target_iface:
            if not latest_backup:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        f"Guided Builder validation failed: Device '{device.hostname}' has no configuration backup "
                        f"to verify interface '{target_iface}'. Run a backup first or have an admin pass skip_interface_check=true."
                    ),
                )
            try:
                verify_interface_exists_in_backup(target_iface, latest_backup.config_text)
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Guided Builder validation failed: {exc}",
                ) from exc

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
