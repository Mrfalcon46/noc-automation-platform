"""
Tasks Package — imports and registers all Celery tasks.
"""

from app.tasks import alert_tasks, config_tasks, device_tasks, escalation_tasks, notification_tasks, whatsapp_tasks

__all__ = [
    "alert_tasks",
    "config_tasks",
    "device_tasks",
    "escalation_tasks",
    "notification_tasks",
    "whatsapp_tasks",
]
