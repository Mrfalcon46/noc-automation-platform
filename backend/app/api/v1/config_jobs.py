"""
Config Jobs & Backups REST API Endpoints.

  POST /api/v1/config-jobs                     → Submit a batch or single configuration push job
  GET  /api/v1/config-jobs                     → List jobs with status filtering
  GET  /api/v1/config-jobs/{job_id}            → Get job progress and per-device results
  GET  /api/v1/config-jobs/backups/{backup_id} → Get full running-config snapshot text (Contract C10)
"""

import asyncio
import hashlib
import re
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user, get_db, require_role
from app.config import get_settings
from app.core.cache import is_device_locked
from app.core.encryption import decrypt_value
from app.core.json_utils import safe_json_loads
from app.models.config_job import ConfigBackup, ConfigJob, ConfigResult, ConfigTemplate
from app.models.device import Credential, Device
from app.models.setting import AppSetting
from app.models.user import User, UserRole
from app.schemas.config_job import (
    ConfigBackupResponse,
    ConfigDiffPreviewRequest,
    ConfigDiffPreviewResponse,
    ConfigJobCreate,
    ConfigJobResponse,
    ConfigRollbackRequest,
    ConfigRollbackResponse,
    PreflightDeviceStatus,
    PreflightRequest,
    PreflightResponse,
    SkippedRollbackLine,
    validate_guided_params,
)
from app.services.audit_service import record_audit_log
from app.services.command_guardrails import find_risky_commands, validate_commands
from app.services.device_sync import is_ip_in_cidrs
from app.services.netmiko_driver import NetmikoDriver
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
        if current_user.role == UserRole.VIEWER and item.results:
            for r in item.results:
                r.rendered_config = None
                r.output_log = None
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
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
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
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

        risky = find_risky_commands(payload.raw_commands)
        if risky:
            if current_user.role != UserRole.ADMIN:
                await record_audit_log(
                    db,
                    actor=current_user,
                    action="config_job.risky_command",
                    target_type="config_job",
                    outcome="denied",
                    details={"commands": [r[0] for r in risky], "device_ids": payload.device_ids},
                )
                await db.commit()
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Risky commands require administrator approval",
                )
            if not payload.confirm_risky:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Risky command(s) require confirm_risky=true: {', '.join(r[1] for r in risky)}",
                )
            await record_audit_log(
                db,
                actor=current_user,
                action="config_job.risky_command",
                target_type="config_job",
                outcome="success",
                details={"commands": [r[0] for r in risky], "device_ids": payload.device_ids},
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

    # Reject reserved internal variable keys starting with "_" (e.g. _credential_id, _stop_on_failure)
    # and recursively validate template variable types and control characters
    user_vars = dict(payload.variables or {})
    try:
        TemplateEngine.validate_variables_recursive(user_vars)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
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
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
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
    resp = ConfigJobResponse.model_validate(job)
    if current_user.role == UserRole.VIEWER and resp.results:
        for r in resp.results:
            r.rendered_config = None
            r.output_log = None
    return resp


# ── Backups & Diff Inspection (Contract C10, H3: ADMIN/ENGINEER only) ─
@router.get("/backups/{backup_id}", response_model=ConfigBackupResponse)
async def get_config_backup(
    backup_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Retrieve redacted switch running-configuration text snapshot (Admin & Engineer only)."""
    backup = await db.scalar(select(ConfigBackup).where(ConfigBackup.id == backup_id))
    if not backup:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Backup snapshot not found")
    return backup


@router.get("/devices/{device_id}/backups", response_model=list[ConfigBackupResponse])
async def list_device_backups(
    device_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
    limit: int = Query(20, ge=1, le=100),
):
    """List historical running-config backups for a specific switch (Admin & Engineer only)."""
    query = (
        select(ConfigBackup)
        .where(ConfigBackup.device_id == device_id)
        .order_by(ConfigBackup.created_at.desc())
        .limit(limit)
    )
    result = await db.execute(query)
    return result.scalars().all()


def _strip_volatile_lines(config_text: str) -> str:
    """Remove timestamps, comments, and volatile markers before comparing config drift."""
    volatile_prefixes = (
        "!",
        "#",
        "building configuration",
        "current configuration",
        "last configuration change",
        "nvram config last updated",
        "ntp clock-period",
    )
    cleaned = [
        ln.rstrip()
        for ln in (config_text or "").splitlines()
        if ln.strip() and not ln.strip().lower().startswith(volatile_prefixes)
    ]
    return "\n".join(cleaned)


def _ios_vlan_proven_absent(backup_text: str, vlan_id: str) -> bool:
    """Return True only if 'show vlan brief' in backup_text proves vlan_id did not exist."""
    lines = (backup_text or "").splitlines()
    in_brief = False
    for ln in lines:
        low = ln.strip().lower()
        if "show vlan brief" in low or (low.startswith("vlan") and "name" in low and "status" in low):
            in_brief = True
            continue
        if in_brief and re.match(rf"^\s*{re.escape(vlan_id)}\b", ln):
            return False
    return in_brief


def _negate_line(line: str, is_huawei: bool, is_juniper: bool) -> tuple[str | None, str | None]:
    """Return (negated_command, skip_reason) for a single configuration line."""
    s = line.strip()
    sl = s.lower()
    if not s or sl in ("quit", "exit", "return", "commit", "#", "!"):
        return None, None
    if sl in ("no shutdown", "undo shutdown"):
        return None, "Refusing to convert 'no shutdown'/'undo shutdown' into 'shutdown' to avoid outage"
    if sl.startswith(("username ", "enable secret", "aaa ", "line vty", "ip ssh", "ssh ")):
        return None, "Sensitive management/access line skipped for safety"
    if is_juniper:
        if s.startswith("set "):
            return "delete " + s[4:], None
        if s.startswith("delete "):
            return "set " + s[7:], None
        return None, "Unsupported Junos line for automatic negation"
    if is_huawei:
        if sl.startswith("undo "):
            return s[5:].strip(), None
        if sl.startswith("port link-type "):
            return "undo port link-type", None
        return f"undo {s}", None
    if sl.startswith("no "):
        return s[3:].strip(), None
    return f"no {s}", None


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


def _build_rollback_commands(
    backup_text: str, vendor: str, pushed_config: str = ""
) -> tuple[str, list[dict[str, str]]]:
    """
    Build surgical, vendor-native rollback commands and return (commands_str, skipped_lines).
    Refuses if no pushed_config or no reversible commands exist.
    """
    v = (vendor or "").lower().strip()
    is_juniper = v in ("juniper_junos", "juniper")
    is_huawei = v in ("huawei_vrp", "huawei", "hp_comware")
    is_ios = v in ("cisco_ios", "cisco_xe")
    exit_cmd = " quit" if is_huawei else " exit"
    backup_lines_lower = {ln.strip().lower() for ln in (backup_text or "").splitlines() if ln.strip()}
    skipped_lines: list[dict[str, str]] = []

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
                vlan_id = current_ctx.split()[1] if len(current_ctx.split()) > 1 else ""
                if is_ios and not _ios_vlan_proven_absent(backup_text, vlan_id):
                    skipped_lines.append({
                        "line": current_ctx,
                        "reason": "Cannot verify VLAN was newly created without 'show vlan brief' in pre-change backup; skipping 'no vlan'",
                    })
                else:
                    neg, reason = _negate_line(current_ctx, is_huawei, is_juniper)
                    if neg:
                        rollback.append(neg)
                    elif reason:
                        skipped_lines.append({"line": current_ctx, "reason": reason})
            elif current_ctx.lower().startswith("acl ") and not existed_in_backup:
                neg, reason = _negate_line(current_ctx, is_huawei, is_juniper)
                if neg:
                    rollback.append(neg)
                elif reason:
                    skipped_lines.append({"line": current_ctx, "reason": reason})
            else:
                prev_block = _extract_block_from_backup(backup_text, current_ctx)
                prev_lower = {b.strip().lower() for b in prev_block}
                block_out: list[str] = [current_ctx]
                modified_prefixes: set[str] = set()
                for sub in ctx_cmds:
                    sl = sub.strip().lower()
                    if sl not in prev_lower:
                        modified_prefixes.add(sl.split()[0] if sl.split() else sl)
                        neg, reason = _negate_line(sub, is_huawei, is_juniper)
                        if neg:
                            block_out.append(f" {neg}")
                        elif reason:
                            skipped_lines.append({"line": sub, "reason": reason})
                for prev_line in prev_block[1:]:
                    pl = prev_line.strip().lower()
                    pl_prefix = pl.split()[0] if pl.split() else pl
                    if pl_prefix in modified_prefixes and pl not in {x.strip().lower() for x in block_out}:
                        block_out.append(prev_line)
                if is_huawei and any(x.strip().lower() == "undo port link-type" for x in block_out):
                    # Huawei VRP requires removing trunk/access VLANs before `undo port link-type`
                    sub_cmds = [x for x in block_out[1:] if x.strip().lower() != "undo port link-type"]
                    block_out = [block_out[0], *sub_cmds, " undo port link-type"]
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
                else:
                    skipped_lines.append({"line": s, "reason": "Previous hostname/sysname not found in backup"})
            elif sl not in backup_lines_lower:
                neg, reason = _negate_line(s, is_huawei, is_juniper)
                if neg:
                    rollback.append(neg)
                elif reason:
                    skipped_lines.append({"line": s, "reason": reason})

        flush_ctx()
        if rollback:
            rendered_rollback = "\n".join(rollback)
            validate_commands(rendered_rollback)
            return rendered_rollback, skipped_lines

    raise ValueError(
        "Cannot generate safe surgical rollback: no pushed_config recorded or no reversible commands found"
    )


@router.post("/backups/{backup_id}/rollback", response_model=ConfigRollbackResponse, status_code=status.HTTP_202_ACCEPTED)
async def rollback_from_backup(
    backup_id: int,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
    payload: ConfigRollbackRequest | None = None,
):
    """
    1-Click Automated Rollback (Contract C10, ADMIN-only).
    Preview-first (confirm=false) returns commands, diff, drift_warning, skipped_lines, and preview_hash.
    confirm=true verifies preview_hash before dispatching Celery rollback job.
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

    orig_res = await db.scalar(select(ConfigResult).where(ConfigResult.backup_id == backup.id))
    if not orig_res and backup.job_id:
        orig_res = await db.scalar(
            select(ConfigResult).where(ConfigResult.job_id == backup.job_id, ConfigResult.device_id == device.id)
        )
    if orig_res and orig_res.job_id:
        orig_job = await db.scalar(select(ConfigJob).where(ConfigJob.id == orig_res.job_id))
        if orig_job and (orig_job.variables or {}).get("_is_rollback"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Cannot rollback a rollback job",
            )

    pushed_config = orig_res.rendered_config if (orig_res and orig_res.rendered_config) else ""
    raw_backup_text = backup.config_text
    if getattr(backup, "raw_config_encrypted", None):
        try:
            raw_backup_text = decrypt_value(backup.raw_config_encrypted)
        except Exception:
            raw_backup_text = backup.config_text

    try:
        rollback_commands, skipped_lines = _build_rollback_commands(raw_backup_text, device.vendor, pushed_config)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    preview_hash = hashlib.sha256(f"{backup.id}:{device.id}:{rollback_commands}".encode()).hexdigest()

    # Drift detection: compare latest snapshot vs post_change snapshot of the job (ignoring volatile lines)
    latest_snap = await db.scalar(
        select(ConfigBackup).where(ConfigBackup.device_id == device.id).order_by(ConfigBackup.created_at.desc()).limit(1)
    )
    post_snap = None
    if orig_res and orig_res.job_id:
        post_snap = await db.scalar(
            select(ConfigBackup)
            .where(ConfigBackup.device_id == device.id, ConfigBackup.job_id == orig_res.job_id, ConfigBackup.backup_type == "post_change")
            .limit(1)
        )
    drift_warning = None
    if latest_snap and post_snap and _strip_volatile_lines(latest_snap.config_text) != _strip_volatile_lines(post_snap.config_text):
        drift_warning = "Configuration drift detected since post-change snapshot; review rollback commands carefully."

    diff = TemplateEngine.generate_diff(
        baseline_config=latest_snap.config_text if latest_snap else backup.config_text,
        candidate_config=rollback_commands + "\n",
        from_file=f"{device.hostname} (current)",
        to_file=f"{device.hostname} (rollback)",
    )

    if not (payload and payload.confirm):
        return ConfigRollbackResponse(
            mode="preview",
            message=f"Rollback preview generated for {device.hostname} (backup #{backup.id})",
            target_device_id=device.id,
            backup_id=backup.id,
            commands=rollback_commands,
            diff=diff,
            drift_warning=drift_warning,
            skipped_lines=[SkippedRollbackLine(**s) for s in skipped_lines],
            preview_hash=preview_hash,
        )

    if not payload.preview_hash or payload.preview_hash != preview_hash:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Rollback confirmation failed: preview_hash is missing or does not match",
        )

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
        details={"backup_id": backup.id, "rollback_job_id": job_uuid, "preview_hash": preview_hash},
    )
    await db.commit()

    execute_config_job_task.delay(job_uuid, [device.id])

    return ConfigRollbackResponse(
        mode="executed",
        message=f"Rollback job dispatched for {device.hostname} restoring backup #{backup.id}",
        rollback_job_id=job_uuid,
        target_device_id=device.id,
        backup_id=backup.id,
        commands=rollback_commands,
        diff=diff,
        drift_warning=drift_warning,
        skipped_lines=[SkippedRollbackLine(**s) for s in skipped_lines],
        preview_hash=preview_hash,
    )


@router.post("/preflight", response_model=PreflightResponse)
async def preflight_config_job(
    payload: PreflightRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """Pre-flight readiness check for target devices (N12)."""
    if payload.credential_id is not None and current_user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only administrators may test with a per-job credential override",
        )

    settings = get_settings()
    override_cred = None
    if payload.credential_id is not None:
        override_cred = await db.scalar(select(Credential).where(Credential.id == payload.credential_id))
        if not override_cred:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Override credential not found")

    default_cred = None
    def_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "default_ssh_credential_id"))
    if def_setting and def_setting.value and def_setting.value.isdigit():
        default_cred = await db.scalar(select(Credential).where(Credential.id == int(def_setting.value)))

    cidr_setting = await db.scalar(select(AppSetting).where(AppSetting.key == "default_cred_eligible_cidrs"))
    eligible_cidrs = safe_json_loads(
        cidr_setting.value if cidr_setting else None, [], context="default_cred_eligible_cidrs"
    )

    devs = (
        await db.execute(
            select(Device)
            .where(Device.id.in_(payload.device_ids))
            .options(selectinload(Device.credential), selectinload(Device.groups))
        )
    ).scalars().unique().all()
    dev_map = {d.id: d for d in devs}

    results: list[PreflightDeviceStatus] = []
    login_candidates: list[tuple[int, Device, Credential]] = []

    for did in payload.device_ids:
        dev = dev_map.get(did)
        if not dev:
            results.append(PreflightDeviceStatus(device_id=did, hostname=f"#{did}", status="needs_review", detail="Device not found"))
            continue
        if getattr(dev, "review_state", "approved") == "needs_review":
            results.append(PreflightDeviceStatus(device_id=dev.id, hostname=dev.hostname, status="needs_review", detail="Device requires admin review"))
            continue
        if (dev.vendor or "").lower().strip() in ("juniper_junos", "juniper"):
            results.append(PreflightDeviceStatus(device_id=dev.id, hostname=dev.hostname, status="vendor_unsupported", detail="juniper_junos push is unsupported"))
            continue

        is_eligible = (
            any(getattr(g, "is_default_cred_eligible", False) for g in (dev.groups or []))
            or is_ip_in_cidrs(dev.ip_address, eligible_cidrs)
        )
        cred = override_cred or dev.credential or (default_cred if is_eligible else None)
        if not cred:
            results.append(PreflightDeviceStatus(device_id=dev.id, hostname=dev.hostname, status="missing_credential", detail="No SSH credential assigned"))
            continue
        allowed_vendors = getattr(cred, "allowed_vendors", None) or []
        if allowed_vendors and (dev.vendor or "").lower() not in [str(v).lower() for v in allowed_vendors]:
            results.append(PreflightDeviceStatus(device_id=dev.id, hostname=dev.hostname, status="vendor_unsupported", detail=f"Credential '{cred.name}' not allowed for '{dev.vendor}'"))
            continue

        if (
            settings.SSH_VERIFY_HOST_KEYS
            and (settings.SSH_HOST_KEY_MODE or "enforce").lower() != "report_only"
            and getattr(dev, "ssh_host_key_status", "unverified") != "approved"
        ):
            results.append(PreflightDeviceStatus(device_id=dev.id, hostname=dev.hostname, status="host_key_unapproved", detail="SSH host key is not approved"))
            continue

        if await is_device_locked(dev.id):
            results.append(PreflightDeviceStatus(device_id=dev.id, hostname=dev.hostname, status="device_locked", detail="Device is locked by an active job"))
            continue

        idx = len(results)
        results.append(PreflightDeviceStatus(device_id=dev.id, hostname=dev.hostname, status="ready", detail="Ready"))
        if payload.test_login:
            login_candidates.append((idx, dev, cred))

    if payload.test_login and login_candidates:
        sem = asyncio.Semaphore(3)
        driver = NetmikoDriver()

        async def _probe(idx: int, dev_obj: Device, cred_obj: Credential):
            async with sem:
                ok, err = await asyncio.to_thread(driver.test_login, dev_obj, cred_obj)
            if not ok:
                results[idx] = PreflightDeviceStatus(
                    device_id=dev_obj.id,
                    hostname=dev_obj.hostname,
                    status="login_failed",
                    detail=err or "SSH login test failed",
                )

        await asyncio.gather(*(_probe(i, d, c) for i, d, c in login_candidates))

    return PreflightResponse(all_ready=all(r.status == "ready" for r in results), devices=results)


@router.post("/preview-diff", response_model=ConfigDiffPreviewResponse)
async def preview_config_diff(
    payload: ConfigDiffPreviewRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN, UserRole.ENGINEER))],
):
    """
    Generate unified visual diff between switch's latest baseline snapshot and candidate config.
    """
    try:
        TemplateEngine.validate_variables_recursive(payload.variables or {})
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    if payload.raw_commands and payload.guided_feature:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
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
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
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
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Guided Builder validation failed: {exc}",
                ) from exc
        else:
            candidate_config = (payload.raw_commands or "").strip() + "\n"
            try:
                validate_commands(candidate_config)
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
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
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=(
                        f"Guided Builder validation failed: Device '{device.hostname}' has no configuration backup "
                        f"to verify interface '{target_iface}'. Run a backup first or have an admin pass skip_interface_check=true."
                    ),
                )
            try:
                verify_interface_exists_in_backup(target_iface, latest_backup.config_text)
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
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
