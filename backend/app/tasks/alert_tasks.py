"""
Periodic Alert Polling Tasks — Queue: default (Contract C3).

Executed by Celery Beat every 60 seconds. Uses the synchronous database session
(SessionLocal) to prevent async event loop crashes inside prefork workers (Contract C2).
"""

from celery import shared_task

from app.core.database import SessionLocal
from app.core.logging import get_logger
from app.services.alert_poller import AlertPollerService

logger = get_logger("tasks.alert")


@shared_task(name="app.tasks.alert_tasks.poll_alerts", queue="default")
def poll_alerts_task() -> dict:
    """
    Periodic task triggered by Celery Beat to fetch new/updated alerts from LibreNMS.
    """
    logger.info("Executing periodic alert polling task...")
    with SessionLocal() as db:
        try:
            poller = AlertPollerService()
            alerts = poller.poll_alerts(db)
            return {
                "status": "success",
                "processed_count": len(alerts),
            }
        except Exception as exc:
            logger.exception(f"Error during alert polling task: {exc}")
            return {
                "status": "error",
                "error": str(exc),
            }
