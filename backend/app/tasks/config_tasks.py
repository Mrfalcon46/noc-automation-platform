"""
Switch Configuration Push Tasks — Queue: config (Contract C3).

Executed by isolated Celery Config Workers.
Uses synchronous SessionLocal for thread safety (Contract C2).
"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from types import SimpleNamespace

from celery import shared_task
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.config import get_settings
from app.core.database import SessionLocal
from app.core.encryption import encrypt_value
from app.core.json_utils import safe_json_loads
from app.core.logging import get_logger
from app.models.config_job import ConfigBackup, ConfigJob, ConfigResult, ConfigTemplate
from app.models.device import Credential, Device
from app.models.setting import AppSetting
from app.schemas.config_job import validate_guided_params
from app.services.backup_redaction import redact_config_secrets
from app.services.command_guardrails import validate_commands
from app.services.device_sync import is_ip_in_cidrs
from app.services.netmiko_driver import NetmikoDriver
from app.services.template_engine import TemplateEngine, render_guided_commands, verify_interface_exists_in_backup

logger = get_logger("tasks.config")


def _record_device_result(
    db,
    job: ConfigJob,
    device_id: int,
    rendered_config: str,
    exec_result: dict,
) -> bool:
    """Persist pre-change backup and execution result on the main DB thread."""
    backup_record = None
    if exec_result.get("pre_change_backup") and not exec_result["pre_change_backup"].startswith("[Backup failed"):
        raw_pre = exec_result["pre_change_backup"]
        backup_record = ConfigBackup(
            device_id=device_id,
            config_text=redact_config_secrets(raw_pre),
            raw_config_encrypted=encrypt_value(raw_pre),
            backup_type="pre_change",
            job_id=job.id,
            created_at=datetime.now(timezone.utc),
        )
        db.add(backup_record)
        db.flush()

    is_success = exec_result["status"] == "success"
    if is_success and exec_result.get("post_change_backup"):
        raw_post = exec_result["post_change_backup"]
        db.add(
            ConfigBackup(
                device_id=device_id,
                config_text=redact_config_secrets(raw_post),
                raw_config_encrypted=encrypt_value(raw_post),
                backup_type="post_change",
                job_id=job.id,
                created_at=datetime.now(timezone.utc),
            )
        )
    result_record = ConfigResult(
        job_id=job.id,
        device_id=device_id,
        status="success" if is_success else "failed",
        rendered_config=rendered_config,
        output_log=exec_result.get("output_log", ""),
        error_message=exec_result.get("error"),
        execution_duration_ms=exec_result.get("duration_ms", 0),
        backup_id=backup_record.id if backup_record else None,
        executed_at=datetime.now(timezone.utc),
    )
    db.add(result_record)

    pending_hk = exec_result.get("pending_host_key")
    if pending_hk and isinstance(pending_hk, tuple) and len(pending_hk) == 2:
        dev_row = db.execute(select(Device).where(Device.id == device_id)).scalar_one_or_none()
        if dev_row:
            dev_row.ssh_host_key_pending_type, dev_row.ssh_host_key_pending_fingerprint = pending_hk
            if dev_row.ssh_host_key_status != "approved":
                dev_row.ssh_host_key_status = "pending"

    if is_success:
        job.success_count += 1
    else:
        job.failed_count += 1

    db.commit()
    return is_success


@shared_task(
    name="app.tasks.config_tasks.execute_config_job",
    queue="config",
    time_limit=get_settings().CONFIG_JOB_TASK_TIME_LIMIT_SECONDS,
    soft_time_limit=max(60, get_settings().CONFIG_JOB_TASK_TIME_LIMIT_SECONDS - 60),
)
def execute_config_job_task(job_id_str: str, device_ids: list[int]) -> dict:
    """
    Execute batch configuration push across multiple target switches.
    Runs on the isolated `config` queue; idempotent under Celery redelivery (M2).
    """
    logger.info(f"Starting execution of config job {job_id_str} across {len(device_ids)} devices...")
    settings = get_settings()
    template_engine = TemplateEngine()

    with SessionLocal() as db:
        job = db.execute(
            select(ConfigJob).where(ConfigJob.job_id == job_id_str)
        ).scalar_one_or_none()

        if not job:
            logger.error(f"ConfigJob {job_id_str} not found in database")
            return {"status": "error", "error": "Job not found"}

        # Idempotency (M2): skip devices that already succeeded on an earlier delivery
        existing_success_ids = set(
            db.execute(
                select(ConfigResult.device_id).where(
                    ConfigResult.job_id == job.id,
                    ConfigResult.status == "success",
                )
            ).scalars().all()
        )
        pending_device_ids = [did for did in device_ids if did not in existing_success_ids]

        now = datetime.now(timezone.utc)
        job.status = "running"
        if not job.started_at:
            job.started_at = now
        job.total_devices = len(device_ids)
        if not existing_success_ids:
            job.success_count = 0
            job.failed_count = 0
        db.commit()

        if not pending_device_ids:
            job.status = "completed"
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
            return {
                "job_id": job_id_str,
                "status": job.status,
                "success_count": job.success_count,
                "failed_count": job.failed_count,
            }

        try:
            template: ConfigTemplate | None = None
            if job.template_id:
                template = db.execute(
                    select(ConfigTemplate).where(ConfigTemplate.id == job.template_id)
                ).scalar_one_or_none()

            # Batch fetch all devices, credentials, and groups in a single query (H1: Eliminate N+1)
            devices_query = (
                select(Device)
                .where(Device.id.in_(pending_device_ids))
                .options(joinedload(Device.credential), joinedload(Device.groups))
            )
            device_map = {d.id: d for d in db.execute(devices_query).scalars().unique().all()}

            stop_on_failure = bool(job.variables.get("_stop_on_failure", False)) if job.variables else False
            canary_first = bool(settings.CONFIG_CANARY_FIRST) or stop_on_failure

            # Resolve job-level override credential (dedicated column) or global default fallback credential
            override_credential: Credential | None = None
            override_cred_id = getattr(job, "credential_id", None)
            if override_cred_id:
                override_credential = db.execute(
                    select(Credential).where(Credential.id == int(override_cred_id))
                ).scalar_one_or_none()

            default_credential: Credential | None = None
            default_setting = db.execute(
                select(AppSetting).where(AppSetting.key == "default_ssh_credential_id")
            ).scalar_one_or_none()
            if default_setting and default_setting.value and default_setting.value.isdigit():
                default_credential = db.execute(
                    select(Credential).where(Credential.id == int(default_setting.value))
                ).scalar_one_or_none()

            cidr_setting = db.execute(
                select(AppSetting).where(AppSetting.key == "default_cred_eligible_cidrs")
            ).scalar_one_or_none()
            eligible_cidrs: list[str] = safe_json_loads(
                cidr_setting.value if cidr_setting else None, [], context="default_cred_eligible_cidrs"
            )

            guided_feature = job.variables.get("_guided_feature") if job.variables else None
            guided_params = job.variables.get("_guided_params") if job.variables else None
            skip_interface_check = bool(job.variables.get("_skip_interface_check", False)) if job.variables else False

            # Prepare detached thread-safe snapshots (workers never touch SQLAlchemy ORM/db)
            work_items = []
            for dev_id in pending_device_ids:
                device = device_map.get(dev_id)
                if not device:
                    logger.warning(f"Device ID {dev_id} not found, skipping")
                    job.failed_count += 1
                    db.commit()
                    continue

                if getattr(device, "review_state", "approved") == "needs_review":
                    logger.warning(f"Device {device.hostname} is flagged 'needs_review'; refusing config push")
                    db.add(ConfigResult(
                        job_id=job.id,
                        device_id=device.id,
                        status="failed",
                        rendered_config="",
                        output_log="",
                        error_message="Device is flagged 'needs_review' and requires admin approval before configuration changes",
                        execution_duration_ms=0,
                        executed_at=datetime.now(timezone.utc),
                    ))
                    job.failed_count += 1
                    db.commit()
                    continue

                if (getattr(device, "vendor", "") or "").lower().strip() in ("juniper_junos", "juniper"):
                    logger.warning(f"Device {device.hostname} uses juniper_junos; push is currently unsupported")
                    db.add(ConfigResult(
                        job_id=job.id,
                        device_id=device.id,
                        status="failed",
                        rendered_config="",
                        output_log="",
                        error_message="Push to juniper_junos is unsupported until a full commit/rollback flow is implemented",
                        execution_duration_ms=0,
                        executed_at=datetime.now(timezone.utc),
                    ))
                    job.failed_count += 1
                    db.commit()
                    continue

                is_eligible = (
                    any(getattr(g, "is_default_cred_eligible", False) for g in (device.groups or []))
                    or is_ip_in_cidrs(device.ip_address, eligible_cidrs)
                )
                credential = override_credential or device.credential or (default_credential if is_eligible else None)
                if credential is None:
                    logger.warning(f"Device {device.hostname} has no credential and is not eligible for default fallback")
                    db.add(ConfigResult(
                        job_id=job.id,
                        device_id=device.id,
                        status="failed",
                        rendered_config="",
                        output_log="",
                        error_message="No SSH credential assigned and device is not eligible for default fallback",
                        execution_duration_ms=0,
                        executed_at=datetime.now(timezone.utc),
                    ))
                    job.failed_count += 1
                    db.commit()
                    continue

                allowed_vendors = getattr(credential, "allowed_vendors", None) or []
                if allowed_vendors and (device.vendor or "").lower() not in [str(v).lower() for v in allowed_vendors]:
                    err = f"Credential '{credential.name}' is not allowed for vendor '{device.vendor}'"
                    logger.warning(f"{device.hostname}: {err}")
                    db.add(ConfigResult(
                        job_id=job.id,
                        device_id=device.id,
                        status="failed",
                        rendered_config="",
                        output_log="",
                        error_message=err,
                        execution_duration_ms=0,
                        executed_at=datetime.now(timezone.utc),
                    ))
                    job.failed_count += 1
                    db.commit()
                    continue

                rendered_config = ""
                if template:
                    try:
                        rendered_config = template_engine.render(template.content, job.variables)
                    except Exception as exc:
                        logger.error(f"Failed rendering template for device {device.hostname}: {exc}")
                        db.add(ConfigResult(
                            job_id=job.id,
                            device_id=device.id,
                            status="failed",
                            rendered_config="",
                            output_log="",
                            error_message=f"Template rendering failed: {exc}",
                            execution_duration_ms=0,
                            executed_at=datetime.now(timezone.utc),
                        ))
                        job.failed_count += 1
                        db.commit()
                        continue
                elif guided_feature and guided_params is not None:
                    try:
                        validated_model = validate_guided_params(guided_feature, guided_params)
                        rendered_config = render_guided_commands(device.vendor, guided_feature, guided_params)
                        target_iface = getattr(validated_model, "port", None) or getattr(validated_model, "interface_name", None)
                        if target_iface and not skip_interface_check:
                            latest_bk = db.execute(
                                select(ConfigBackup)
                                .where(ConfigBackup.device_id == device.id)
                                .order_by(ConfigBackup.created_at.desc())
                                .limit(1)
                            ).scalar_one_or_none()
                            if not latest_bk:
                                raise ValueError(
                                    f"Device '{device.hostname}' has no configuration backup to verify interface '{target_iface}'"
                                )
                            verify_interface_exists_in_backup(target_iface, latest_bk.config_text)
                    except Exception as exc:
                        logger.error(f"Guided command validation/rendering failed for {device.hostname}: {exc}")
                        db.add(ConfigResult(
                            job_id=job.id,
                            device_id=device.id,
                            status="failed",
                            rendered_config="",
                            output_log="",
                            error_message=f"Guided validation failed: {exc}",
                            execution_duration_ms=0,
                            executed_at=datetime.now(timezone.utc),
                        ))
                        job.failed_count += 1
                        db.commit()
                        continue
                else:
                    rendered_config = job.raw_commands or ""

                try:
                    validate_commands(rendered_config)
                except ValueError as guard_exc:
                    logger.warning(f"Command guardrail blocked job {job_id_str} for {device.hostname}: {guard_exc}")
                    db.add(ConfigResult(
                        job_id=job.id,
                        device_id=device.id,
                        status="failed",
                        rendered_config="",
                        output_log="",
                        error_message=str(guard_exc),
                        execution_duration_ms=0,
                        executed_at=datetime.now(timezone.utc),
                    ))
                    job.failed_count += 1
                    db.commit()
                    continue

                dev_snap = SimpleNamespace(
                    id=device.id,
                    hostname=device.hostname,
                    ip_address=device.ip_address,
                    vendor=device.vendor,
                    ssh_host_key_fingerprint=device.ssh_host_key_fingerprint,
                    ssh_host_key_type=device.ssh_host_key_type,
                    ssh_host_key_status=device.ssh_host_key_status,
                )
                cred_snap = (
                    SimpleNamespace(
                        name=credential.name,
                        username=credential.username,
                        encrypted_password=credential.encrypted_password,
                        encrypted_enable_secret=getattr(credential, "encrypted_enable_secret", None),
                    )
                    if credential
                    else None
                )
                work_items.append((dev_snap, cred_snap, rendered_config))

            def _push_one(item):
                dev_s, cred_s, cfg = item
                try:
                    res = NetmikoDriver().push_configuration(device=dev_s, config_commands=cfg, credential=cred_s)
                except Exception as exc:
                    logger.exception(f"Unhandled worker exception for {dev_s.hostname}: {exc}")
                    res = {
                        "status": "failed",
                        "output_log": "",
                        "duration_ms": 0,
                        "pre_change_backup": "",
                        "error": f"Worker execution error: {exc}",
                    }
                return dev_s.id, cfg, res

            def _is_auth_failure(res: dict) -> bool:
                return bool(res.get("auth_failed")) or "authentication failed" in (res.get("error") or "").lower()

            def _mark_remaining_skipped(items, reason: str) -> None:
                for rem_dev, _, _ in items:
                    db.add(ConfigResult(
                        job_id=job.id,
                        device_id=rem_dev.id,
                        status="skipped",
                        rendered_config="",
                        output_log=f"[SKIPPED] {reason}",
                        error_message=reason,
                        execution_duration_ms=0,
                        executed_at=datetime.now(timezone.utc),
                    ))
                    job.failed_count += 1
                db.commit()

            consecutive_auth_failures = 0
            max_consec_auth = max(1, int(settings.CONFIG_MAX_CONSECUTIVE_AUTH_FAILURES))

            # Canary-first is the default for batches > 1 device (N8)
            parallel_items = work_items
            if canary_first and len(work_items) > 1:
                canary_dev_id, canary_cfg, canary_res = _push_one(work_items[0])
                canary_ok = _record_device_result(db, job, canary_dev_id, canary_cfg, canary_res)
                if not canary_ok:
                    if _is_auth_failure(canary_res):
                        consecutive_auth_failures += 1
                    remaining_items = work_items[1:]
                    logger.warning(
                        f"Canary device {work_items[0][0].hostname} failed. "
                        f"Skipping {len(remaining_items)} remaining devices."
                    )
                    _mark_remaining_skipped(remaining_items, "Aborted due to prior device failure in batch")
                    parallel_items = []
                else:
                    consecutive_auth_failures = 0
                    parallel_items = work_items[1:]

            # Run remaining (or all) switches concurrently with bounded parallelism + auth circuit breaker
            if parallel_items:
                max_workers = min(max(1, int(settings.CONFIG_MAX_PARALLEL_WORKERS)), len(parallel_items))
                with ThreadPoolExecutor(max_workers=max_workers) as pool:
                    futures_map = {pool.submit(_push_one, item): item for item in parallel_items}
                    completed_ids: set[int] = set()
                    aborted_auth = False
                    for fut in as_completed(futures_map):
                        dev_id, cfg, exec_res = fut.result()
                        completed_ids.add(dev_id)
                        ok = _record_device_result(db, job, dev_id, cfg, exec_res)
                        if not ok and _is_auth_failure(exec_res):
                            consecutive_auth_failures += 1
                            if consecutive_auth_failures >= max_consec_auth:
                                aborted_auth = True
                                for f_rem in futures_map:
                                    f_rem.cancel()
                                remaining_unprocessed = [
                                    item for _, item in futures_map.items()
                                    if item[0].id not in completed_ids
                                ]
                                if remaining_unprocessed:
                                    _mark_remaining_skipped(
                                        remaining_unprocessed,
                                        f"Aborted after {consecutive_auth_failures} consecutive authentication failures",
                                    )
                                break
                        elif ok:
                            consecutive_auth_failures = 0
                    if aborted_auth:
                        logger.warning(f"Job {job_id_str} stopped after {consecutive_auth_failures} consecutive auth failures")

            # Finalize job status
            finish_time = datetime.now(timezone.utc)
            job.completed_at = finish_time

            if job.failed_count == 0 and job.success_count > 0:
                job.status = "completed"
            elif job.success_count > 0 and job.failed_count > 0:
                job.status = "partially_failed"
            else:
                job.status = "failed"

            db.commit()
            logger.info(f"Finished config job {job_id_str}: Status={job.status}, Success={job.success_count}, Failed={job.failed_count}")

            return {
                "job_id": job_id_str,
                "status": job.status,
                "success_count": job.success_count,
                "failed_count": job.failed_count,
            }
        except Exception as task_exc:
            logger.exception(f"Unhandled error during config job {job_id_str}: {task_exc}")
            job.status = "failed"
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
            return {
                "job_id": job_id_str,
                "status": "failed",
                "error": str(task_exc),
            }

