"""
Switch Configuration Push Tasks — Queue: config (Contract C3).

Executed by isolated Celery Config Workers.
Uses synchronous SessionLocal for thread safety (Contract C2).
"""

from datetime import datetime, timezone

from celery import shared_task
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.core.database import SessionLocal
from app.core.logging import get_logger
from app.models.config_job import ConfigBackup, ConfigJob, ConfigResult, ConfigTemplate
from app.models.device import Credential, Device
from app.models.setting import AppSetting
from app.services.netmiko_driver import NetmikoDriver
from app.services.template_engine import TemplateEngine, render_guided_commands

logger = get_logger("tasks.config")


@shared_task(name="app.tasks.config_tasks.execute_config_job", queue="config")
def execute_config_job_task(job_id_str: str, device_ids: list[int]) -> dict:
    """
    Execute batch configuration push across multiple target switches.
    Runs on the isolated `config` queue.
    """
    logger.info(f"Starting execution of config job {job_id_str} across {len(device_ids)} devices...")
    driver = NetmikoDriver()
    template_engine = TemplateEngine()

    with SessionLocal() as db:
        job = db.execute(
            select(ConfigJob).where(ConfigJob.job_id == job_id_str)
        ).scalar_one_or_none()

        if not job:
            logger.error(f"ConfigJob {job_id_str} not found in database")
            return {"status": "error", "error": "Job not found"}

        now = datetime.now(timezone.utc)
        job.status = "running"
        job.started_at = now
        job.total_devices = len(device_ids)
        job.success_count = 0
        job.failed_count = 0
        db.commit()

        try:
            template: ConfigTemplate | None = None
            if job.template_id:
                template = db.execute(
                    select(ConfigTemplate).where(ConfigTemplate.id == job.template_id)
                ).scalar_one_or_none()

            # Batch fetch all devices and credentials in a single query (H1: Eliminate N+1)
            devices_query = (
                select(Device)
                .where(Device.id.in_(device_ids))
                .options(joinedload(Device.credential))
            )
            device_map = {d.id: d for d in db.execute(devices_query).scalars().unique().all()}

            stop_on_failure = bool(job.variables.get("_stop_on_failure", False)) if job.variables else False

            # Resolve job-level override credential or global default fallback credential
            override_credential: Credential | None = None
            override_cred_id = job.variables.get("_credential_id") if job.variables else None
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

            for idx, dev_id in enumerate(device_ids):
                device = device_map.get(dev_id)
                if not device:
                    logger.warning(f"Device ID {dev_id} not found, skipping")
                    job.failed_count += 1
                    db.commit()
                    continue

                credential = override_credential or device.credential or default_credential

                # Render template, per-vendor guided commands, or raw commands
                rendered_config = ""
                guided_feature = job.variables.get("_guided_feature") if job.variables else None
                guided_params = job.variables.get("_guided_params") if job.variables else None
                if template:
                    try:
                        rendered_config = template_engine.render(template.content, job.variables)
                    except Exception as exc:
                        logger.error(f"Failed rendering template for device {device.hostname}: {exc}")
                        result = ConfigResult(
                            job_id=job.id,
                            device_id=device.id,
                            status="failed",
                            rendered_config="",
                            output_log="",
                            error_message=f"Template rendering failed: {exc}",
                            execution_duration_ms=0,
                            executed_at=datetime.now(timezone.utc),
                        )
                        db.add(result)
                        job.failed_count += 1
                        db.commit()
                        continue
                elif guided_feature and guided_params is not None:
                    rendered_config = render_guided_commands(device.vendor, guided_feature, guided_params)
                else:
                    rendered_config = job.raw_commands or ""

                # Push configuration via Netmiko
                exec_result = driver.push_configuration(
                    device=device,
                    config_commands=rendered_config,
                    credential=credential,
                )

                # Store pre-change backup if obtained (Contract C10)
                backup_record = None
                if exec_result.get("pre_change_backup") and not exec_result["pre_change_backup"].startswith("[Backup failed"):
                    backup_record = ConfigBackup(
                        device_id=device.id,
                        config_text=exec_result["pre_change_backup"],
                        backup_type="pre_change",
                        job_id=job.id,
                        created_at=datetime.now(timezone.utc),
                    )
                    db.add(backup_record)
                    db.flush()

                # Create ConfigResult
                is_success = exec_result["status"] == "success"
                result_record = ConfigResult(
                    job_id=job.id,
                    device_id=device.id,
                    status="success" if is_success else "failed",
                    rendered_config=rendered_config,
                    output_log=exec_result.get("output_log", ""),
                    error_message=exec_result.get("error"),
                    execution_duration_ms=exec_result.get("duration_ms", 0),
                    backup_id=backup_record.id if backup_record else None,
                    executed_at=datetime.now(timezone.utc),
                )
                db.add(result_record)

                if is_success:
                    job.success_count += 1
                else:
                    job.failed_count += 1

                db.commit()

                # Circuit Breaker: Stop on First Failure
                if not is_success and stop_on_failure:
                    remaining_ids = device_ids[idx + 1 :]
                    if remaining_ids:
                        logger.warning(
                            f"Circuit breaker triggered: device {device.hostname} failed. "
                            f"Aborting execution for {len(remaining_ids)} remaining devices."
                        )
                        for rem_id in remaining_ids:
                            rem_record = ConfigResult(
                                job_id=job.id,
                                device_id=rem_id,
                                status="skipped",
                                rendered_config="",
                                output_log="[SKIPPED] Batch aborted by stop-on-failure circuit breaker.",
                                error_message="Aborted due to prior device failure in batch",
                                execution_duration_ms=0,
                                executed_at=datetime.now(timezone.utc),
                            )
                            db.add(rem_record)
                            job.failed_count += 1
                        db.commit()
                    break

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

