"""
Celery Application Configuration — Contracts C3 & C4.

Queue Starvation Isolation (C3):
  - config_tasks.*  → 'config' queue (heavy switch automation)
  - everything else → 'default' queue (alerts, tickets, notifications)

Hardware Execution Safety (C4):
  - visibility_timeout = 21600 (6 hours) — prevents redelivery during long pushes
  - task_acks_late = True — message acked only after task completes
  - task_reject_on_worker_lost = True — re-queues if worker crashes mid-task
"""

from celery import Celery
from celery.signals import worker_process_init

from app.config import get_settings

settings = get_settings()

celery_app = Celery(
    "noc_platform",
    broker=settings.CELERY_BROKER_URL,
)

# ── Celery Configuration ────────────────────────────────────────
celery_app.conf.update(
    # Reliability Quartet (Contract C4)
    broker_transport_options={
        "visibility_timeout": settings.CELERY_VISIBILITY_TIMEOUT,
    },
    task_acks_late=True,
    task_reject_on_worker_lost=True,

    # Queue Routing (Contract C3)
    task_routes={
        "app.tasks.config_tasks.*": {"queue": "config"},
        "*": {"queue": "default"},
    },
    task_default_queue="default",

    # Serialization
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,

    # Result backend (using Redis cache)
    result_backend=settings.CACHE_REDIS_URL,
    result_expires=3600,  # Results expire after 1 hour

    # Periodic schedule (F-3): drives the LibreNMS ingestion loop.
    # Without this, Celery Beat ships no tasks and alert/device sync never runs.
    beat_schedule={
        "poll-librenms-alerts": {
            "task": "app.tasks.alert_tasks.poll_alerts",
            "schedule": settings.ALERT_POLL_INTERVAL_SECONDS,
        },
        "sync-librenms-devices": {
            "task": "app.tasks.device_tasks.sync_devices",
            "schedule": settings.DEVICE_SYNC_INTERVAL_SECONDS,
        },
        "escalate-unacknowledged-tickets": {
            "task": "app.tasks.escalation_tasks.check_unacknowledged_tickets_escalation",
            "schedule": 120.0,
        },
    },

    # Worker settings
    worker_prefetch_multiplier=1,  # Fair scheduling with acks_late
    worker_max_tasks_per_child=100,  # Restart child after 100 tasks (memory safety)
)

# ── Auto-discover tasks in app/tasks/ ────────────────────────────
celery_app.autodiscover_tasks(["app.tasks"])


# ── Worker Process Init Signal ───────────────────────────────────
# Dispose the inherited sync_engine after fork() to prevent shared
# database connections across forked worker processes.
@worker_process_init.connect
def dispose_engine_on_fork(**kwargs):
    """
    After prefork creates a child process, dispose the engine so each
    child creates its own fresh connection pool.
    """
    from app.core.database import sync_engine
    sync_engine.dispose()
