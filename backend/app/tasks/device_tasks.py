"""
Periodic Device Inventory Synchronization Tasks — Queue: default (Contract C3).

Executed by Celery Beat every 300 seconds (5 minutes) or on demand via API/CLI.
"""

from celery import shared_task

from app.core.database import SessionLocal
from app.core.logging import get_logger
from app.services.device_sync import DeviceSyncService

logger = get_logger("tasks.device")


@shared_task(name="app.tasks.device_tasks.sync_devices", queue="default")
def sync_devices_task() -> dict:
    """
    Periodic task triggered by Celery Beat to sync network device inventory from LibreNMS.
    """
    logger.info("Executing device inventory synchronization task...")
    with SessionLocal() as db:
        try:
            syncer = DeviceSyncService()
            created, updated = syncer.sync_devices(db)
            return {
                "status": "success",
                "created": created,
                "updated": updated,
            }
        except Exception as exc:
            logger.exception(f"Error during device sync task: {exc}")
            return {
                "status": "error",
                "error": str(exc),
            }
