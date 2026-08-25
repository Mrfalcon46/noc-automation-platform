# Production Risk Assessment & Hardening Matrix

Comprehensive review covering all 23 architectural bottlenecks, security vulnerabilities, queue starvation hazards, and contract guarantees.

---

## Complete Risk & Resolution Matrix

| # | Identified Risk / Blind Spot | Impact | Concrete Mitigation Applied |
|:--|:---|:---|:---|
| 1 | **Frontend/Backend Schema Drift** | 🟡 Medium | Added `backend/scripts/export_openapi.py` + `frontend/package.json` codegen (`schema.d.ts`) + `.github/workflows/ci.yml` verifying `git diff --exit-code` on PRs. |
| 2 | **Celery Queue Starvation During Bulk Pushes** | 🔴 Critical | Dedicated queue routing in `celery_app.py` (`app.tasks.config_tasks.*` ➔ `config` queue; `*` ➔ `default` queue). Deployed dual workers: `celery-worker-default` (`-Q default -c 4` for 60s alert polling/dispatch) and `celery-worker-config` (`-Q config -c 2` for switch pushes). |
| 3 | **Async Engine + Prefork Celery Crash** | 🔴 Critical | `core/database.py` provides **Dual Engines**: `async_engine`/`AsyncSessionLocal` (FastAPI) and `sync_engine`/`SessionLocal` (Celery/CLI/Alembic). Connected `worker_process_init` signal calling `sync_engine.dispose()` to prevent cross-fork socket sharing. |
| 4 | **Untested Notification Fallback Chain** | 🟡 Medium | Added `tests/unit/test_notification_fallback.py` asserting that Evolution API HTTP 500/timeout triggers `ticket.notification_status = "failed"` and dispatches email via `email_service.py`. |
| 5 | **Celery Redelivery & Multi-Worker Hardware Collision** | 🔴 Critical | Set `visibility_timeout = 21600` (6 hours) alongside `acks_late=True` and `reject_on_worker_lost=True`. Plus atomic per-device Redis locking (`SET lock:device:{id} {job_id} NX EX 3600`). |
| 6 | **Untested Device Lock & Deduplication Safety** | 🔴 Critical | Added `tests/unit/test_device_lock.py` (`fakeredis` lock contention assertion) and `tests/unit/test_alert_dedup.py` (idempotency assertion), plus `respx` in `requirements-dev.txt`. |
| 7 | **Lost Assignment Audit History** | 🟡 Medium | Restored `TicketAssignment` model (`id`, `ticket_id`, `engineer_id`, `assigned_by`, `assigned_at`, `reason`) in `models/ticket.py`. |
| 8 | **Alert Task Redelivery & Duplicate Tickets** | 🔴 High | Database-level `UNIQUE` index on `Alert.librenms_alert_id` and `Ticket.alert_id`. Atomic `ON CONFLICT DO NOTHING` upsert in `services/alert_poller.py`. |
| 9 | **Missing `ConfigTemplate` Model & CRUD** | 🟡 Medium | Restored `ConfigTemplate` in `models/config_job.py` and added `api/v1/templates.py` (`GET`, `POST`, `PUT`, `DELETE`, `POST /preview`). |
| 10 | **Python Stdlib `email` Namespace Shadowing** | 🟡 Medium | Renamed `services/email.py` ➔ `services/email_service.py` to prevent import collision with Python `email.mime`. |
| 11 | **Inaccurate Service Naming** | 🟢 Low | Renamed `services/whatsapp.py` ➔ `services/evolution.py` reflecting Evolution API client. |
| 12 | **Missing Settings Backend & QR Proxy** | 🔴 High | Created `models/setting.py` (`AppSetting` model in DB), `api/v1/settings.py`, and `api/v1/notifications.py` (proxies Evolution API QR code & connection status). |
| 13 | **Config Backup Storage Ambiguity** | 🟡 Medium | Settled single source of truth: `config_backups.config_text` in PostgreSQL. Guaranteed transactional consistency, SQL diffing, and zero volume sync bugs across worker replicas during rollback. |
| 14 | **Silent WhatsApp Disconnection / Ban Risk** | 🔴 High | Added `ticket.notification_status = "failed"`, dashboard persistent red warning banner, and automatic SMTP email fallback in `tasks/notification_tasks.py`. |
| 15 | **Missing WhatsApp Gateway Service** | 🔴 High | Added `whatsapp-gateway` (Evolution API v2.1.2) with persistent `evolution_instances` volume to `docker-compose.yml`. |
| 16 | **Multi-Replica Alembic Race Condition** | 🔴 High | Dedicated one-off `migration` init-service in `docker-compose.yml` (`restart: "no"`). Backend replicas depend on `migration: service_completed_successfully`. |
| 17 | **FastAPI Gunicorn Container Trap** | 🔴 High | Single Uvicorn process per replica, scaled via Docker Compose replicas (`deploy.replicas: 2`), load-balanced by Nginx. |
| 18 | **Redis Eviction & Job Loss** | 🔴 High | Split into two Redis instances: `redis-broker` (`noeviction`) and `redis-cache` (`allkeys-lru`). |
| 19 | **Celery Code Duplication & Drift** | 🟡 Medium | Single unified Docker image (`noc_backend:latest`) reused across API, Workers, Beat, and Migration. |
| 20 | **Celery Subpackage Auto-Discovery Bug** | 🔴 High | `app/tasks/__init__.py` explicitly exports all task modules (`alert_tasks`, `config_tasks`, `device_tasks`, `notification_tasks`). |
| 21 | **Jinja2 Template Injection (RCE)** | 🔴 Critical | Implemented `core/templating.py` with `jinja2.sandbox.SandboxedEnvironment` prohibiting attribute access (`__class__`, `__mro__`). Asserted in `test_jinja_templates.py`. |
| 22 | **`noc` CLI Executable Registration** | 🟡 Medium | Added `backend/pyproject.toml` (`[project.scripts] noc = "app.cli.entrypoint:cli"`) and `pip install -e .` in Dockerfile. |
| 23 | **Missing Liveness & Readiness Probes** | 🔴 High | Added `api/v1/health.py` with `/health` and `/health/ready` (DB pool + Redis broker validation) for Docker Compose `healthcheck`. |
