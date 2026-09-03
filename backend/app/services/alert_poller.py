"""
Idempotent Alert Polling & Deduplication Service — Contract C4.

Ingests alerts from LibreNMS, deduplicates on `librenms_alert_id`, maintains
alert history logs, and associates alerts with network devices.
"""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.alert import Alert, AlertHistory
from app.models.device import Device
from app.services.librenms import LibreNMSClient

logger = get_logger("alert_poller")


class AlertPollerService:
    """Handles polling alerts from LibreNMS and upserting into the local database."""

    def __init__(self, librenms_client: LibreNMSClient | None = None):
        self.client = librenms_client or LibreNMSClient()

    def process_raw_alerts(self, db: Session, raw_alerts: list[dict[str, Any]]) -> list[Alert]:
        """
        Process a list of raw alert dicts from LibreNMS.
        Synchronous method designed for Celery workers using SessionLocal.
        """
        processed_alerts: list[Alert] = []

        for item in raw_alerts:
            librenms_alert_id = item.get("id") or item.get("alert_id")
            if not librenms_alert_id:
                continue

            rule_name = item.get("rule", "Unknown Alert Rule")
            severity_str = str(item.get("severity", "critical")).lower()
            state = item.get("state", 1)  # 1 = active, 0 = cleared, 2 = ack
            message = item.get("msg") or item.get("message") or f"{rule_name} triggered"
            device_hostname = item.get("hostname")
            librenms_device_id = item.get("device_id")

            # Map status from LibreNMS state
            if state == 0:
                current_status = "cleared"
            elif state == 2:
                current_status = "acknowledged"
            else:
                current_status = "active"

            # Map severity
            if "crit" in severity_str:
                severity = "critical"
            elif "warn" in severity_str:
                severity = "warning"
            else:
                severity = "ok"

            # Look up associated device
            device: Device | None = None
            if librenms_device_id:
                device = db.execute(
                    select(Device).where(Device.librenms_id == librenms_device_id)
                ).scalar_one_or_none()
            if not device and device_hostname:
                device = db.execute(
                    select(Device).where(Device.hostname == device_hostname)
                ).scalar_one_or_none()

            # Check if alert already exists in database (Idempotent lookup)
            alert = db.execute(
                select(Alert).where(Alert.librenms_alert_id == librenms_alert_id)
            ).scalar_one_or_none()

            now = datetime.now(timezone.utc)

            if alert:
                # Existing alert — check for status change
                status_changed = alert.status != current_status
                alert.last_triggered_at = now
                alert.message = message
                alert.details = item

                if status_changed:
                    old_status = alert.status
                    alert.status = current_status
                    if current_status == "cleared":
                        alert.cleared_at = now

                    # Log to history
                    history_entry = AlertHistory(
                        alert_id=alert.id,
                        status=current_status,
                        message=f"Status transitioned from '{old_status}' to '{current_status}'",
                        created_at=now,
                    )
                    db.add(history_entry)
                    logger.info(f"Alert {alert.id} ({rule_name}) changed status to {current_status}")

                    if current_status == "active":
                        try:
                            from app.services.ticket_service import TicketService
                            TicketService().create_ticket_from_alert(db, alert)
                        except Exception as ticket_exc:
                            logger.warning(f"Could not auto-create ticket for transitioned alert {alert.id}: {ticket_exc}")

                processed_alerts.append(alert)
            else:
                # New alert — create record
                new_alert = Alert(
                    librenms_alert_id=librenms_alert_id,
                    rule_name=rule_name,
                    severity=severity,
                    status=current_status,
                    message=message,
                    details=item,
                    device_id=device.id if device else None,
                    first_triggered_at=now,
                    last_triggered_at=now,
                    cleared_at=now if current_status == "cleared" else None,
                )
                db.add(new_alert)
                db.flush()  # Generate alert.id

                # Create initial history log
                history_entry = AlertHistory(
                    alert_id=new_alert.id,
                    status=current_status,
                    message=f"New alert triggered on device '{device_hostname or 'unknown'}': {message}",
                    created_at=now,
                )
                db.add(history_entry)
                logger.info(f"Created new alert {new_alert.id} ({rule_name}) on device {device_hostname}")

                # Automatically trigger incident ticket creation and engineer assignment (C-8)
                if current_status == "active":
                    try:
                        from app.services.ticket_service import TicketService
                        TicketService().create_ticket_from_alert(db, new_alert)
                    except Exception as ticket_exc:
                        logger.warning(f"Could not auto-create ticket for new alert {new_alert.id}: {ticket_exc}")

                processed_alerts.append(new_alert)

        db.commit()
        return processed_alerts

    def poll_alerts(self, db: Session) -> list[Alert]:
        """Poll LibreNMS and process all returned alerts."""
        raw_alerts = self.client.sync_get_alerts()
        logger.info(f"Polled {len(raw_alerts)} raw alerts from LibreNMS")
        return self.process_raw_alerts(db, raw_alerts)
