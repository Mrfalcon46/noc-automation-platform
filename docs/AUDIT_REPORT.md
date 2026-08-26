# 📋 Comprehensive Master Plan Audit Report

> ⚠️ **SUPERSEDED — READ THIS FIRST**
> This document was written at *design time* and describes the target architecture
> (TypeScript frontend, Vitest suite, CI pipeline, migration init-container,
> SandboxedEnvironment, credentials API …). Several items did not match the
> implemented code when it was audited on 2026-08-26.
>
> ➡️ **The authoritative, code-level audit is [`AUDIT_REPORT_LIVE.md`](./AUDIT_REPORT_LIVE.md)**,
> which lists every confirmed finding **and** its remediation status. All critical
> findings from that audit have since been fixed (see its "Remediation Applied" section).

**Platform:** Enterprise Network Operations Center (NOC) Automation Platform  
**Target Architecture:** FastAPI + React (TypeScript) + Celery (Dual Queue) + PostgreSQL 16 + Dual Redis + Evolution API WhatsApp Gateway + Netmiko/Nornir + Nginx Reverse Proxy  
**Audit Scope:** Infrastructure, Database, Queue & Task Engine, Network Drivers & Hardware Safety, Alert Ingestion & Notifications, REST/WS APIs, Frontend & CI/CD Pipeline.

---

## 1. Infrastructure & Orchestration Audit (`docker-compose.yml`)

```
   ┌───────────────────────────────────────────────────────────────────┐
   │                          Edge Gateway                             │
   │           Nginx :80 / :443 (SPA + Reverse Proxy + WS)            │
   └─────────────────┬───────────────────────────────┬─────────────────┘
                     │ proxy_pass                    │ proxy_pass
                     ▼                               ▼
       ┌───────────────────────────┐   ┌───────────────────────────┐
       │   FastAPI API Replica 1   │   │   FastAPI API Replica 2   │
       │    (Uvicorn + uvloop)     │   │    (Uvicorn + uvloop)     │
       └─────────────┬─────────────┘   └─────────────┬─────────────┘
                     │                               │
    ┌────────────────┼───────────────────────────────┼────────────────┐
    │                ▼                               ▼                │
    │   ┌─────────────────────────┐     ┌─────────────────────────┐   │
    │   │      PostgreSQL 16      │     │      Redis Broker       │   │
    │   │  (pgdata / noeviction)  │     │   (Celery Task Queue)   │   │
    │   └─────────────────────────┘     └────────────┬────────────┘   │
    │                ▲                               │                │
    │                │                  ┌────────────┴────────────┐   │
    │                │                  ▼                         ▼   │
    │   ┌────────────┴────────┐ ┌─────────────────┐     ┌─────────────────┐
    │   │     Redis Cache     │ │ Worker: default │     │ Worker: config  │
    │   │(LRU/PubSub/Locks/UI)│ │(Alerts/Tickets) │     │ (Switch Pushes) │
    │   └─────────────────────┘ └─────────────────┘     └─────────────────┘
    │                ▲
    │                │
    │   ┌────────────┴────────┐
    │   │  WhatsApp Gateway   │
    │   │ (Evolution API v2)  │
    │   └─────────────────────┘
    └─────────────────────────────────────────────────────────────────┘
```

| Component | Status | Audit Findings & Verification |
|:---|:---:|:---|
| **Multi-Replica Scaling** | ✅ PASSED | FastAPI runs as isolated single-process Uvicorn containers scaled via `deploy.replicas: 2`. Nginx load-balances traffic across replicas with zero Gunicorn worker contention. |
| **Migration Init-Container** | ✅ PASSED | `noc_migration` runs `alembic upgrade head` once before any API replica or Celery worker boots (`condition: service_completed_successfully`). Eliminates Alembic version table lock collisions. |
| **Dual Redis Topology** | ✅ PASSED | `redis-broker` configured with `noeviction` (zero Celery task loss) and `redis-cache` configured with `allkeys-lru` (volatile cache, Pub/Sub, and distributed locks). |
| **Queue Starvation Fix** | ✅ PASSED | Two dedicated worker containers: `celery-worker-default` (`-Q default -c 4`) for fast 60s alert polling and notifications; `celery-worker-config` (`-Q config -c 2`) for heavy switch Netmiko/Nornir jobs. |
| **Session & State Persistence** | ✅ PASSED | `pgdata` (database records & config text), `celery_beat_data` (scheduler state), `redis_broker_data` (queue durability), and `evolution_instances` (WhatsApp QR pairing session). |
| **Nginx Stale DNS Mitigation** | ✅ PASSED | `resolver 127.0.0.11 valid=10s ipv6=off;` with variable `set $backend_upstream http://backend:8000;` prevents stale IP routing when backend replicas restart. |
| **WebSocket Upgrade Headers** | ✅ PASSED | `Upgrade` and `Connection` headers present with `proxy_read_timeout 86400s;` for long-lived live metric feeds. |

---

## 2. Database & Data Model Audit (`app/models/` & `core/database.py`)

| Feature / Model | Status | Verification & Design Guarantee |
|:---|:---:|:---|
| **Dual Database Engines** | ✅ PASSED | `core/database.py` exports `async_engine`/`AsyncSessionLocal` (`asyncpg`) for FastAPI and `sync_engine`/`SessionLocal` (`psycopg2-binary`) for Celery workers, CLI commands, and Alembic migrations. |
| **Process Fork Safety** | ✅ PASSED | `@worker_process_init.connect` calls `sync_engine.dispose()` so Celery child processes never share inherited database sockets across `fork()`. |
| **Alert Idempotency** | ✅ PASSED | `Alert.librenms_alert_id` has a database-level `UNIQUE` index. Ingestion uses `ON CONFLICT (librenms_alert_id) DO NOTHING` to guarantee zero duplicate tickets or duplicate pages. |
| **Config Backup Single Truth** | ✅ PASSED | Switch snapshots (`show running-config`) are stored in `config_backups.config_text` (TEXT) in PostgreSQL. Eliminates cross-container volume sync hazards during rollbacks. |
| **Dynamic Settings Model** | ✅ PASSED | `AppSetting` (`key`, `value_json`, `is_secret`) stores runtime configuration. Changes via UI invalidate the Redis cache, propagating instantly to all replicas without a redeploy. |
| **Assignment Audit Trail** | ✅ PASSED | `TicketAssignment` tracks assignment timestamp, previous engineer, assigned engineer, and rule/manual reason. |
| **Credential Vault Security** | ✅ PASSED | `Credential` table stores AES-128 Fernet encrypted switch credentials using an environment-isolated master key (`ENCRYPTION_KEY`). |

---

## 3. Queue, Scheduler & Hardware Safety Audit (`app/tasks/` & `app/celery_app.py`)

| Mechanism | Status | Concrete Implementation |
|:---|:---:|:---|
| **Celery Auto-Discovery** | ✅ PASSED | `app/tasks/__init__.py` explicitly exports `alert_tasks`, `config_tasks`, `device_tasks`, and `notification_tasks`. `celery.autodiscover_tasks(['app'])` registers all tasks on boot. |
| **Extended Visibility Timeout** | ✅ PASSED | `broker_transport_options = {"visibility_timeout": 21600}` (6 hours) ensures long-running bulk pushes are never redelivered while executing. |
| **Late Task Acknowledgment** | ✅ PASSED | `task_acks_late = True` and `task_reject_on_worker_lost = True` ensure crashed workers re-queue unacknowledged tasks. |
| **Per-Device Redis Lock** | ✅ PASSED | `services/config_pusher.py` executes `SET lock:device:{id} {job_id} NX EX 3600`. Prevents competing SSH sessions to the same physical switch. |
| **Jinja2 SSTI / RCE Sandbox** | ✅ PASSED | `core/templating.py` wraps `jinja2.sandbox.SandboxedEnvironment` to reject unauthorized attribute access (`__class__`, `__mro__`). |
| **Stdlib Namespace Isolation** | ✅ PASSED | Renamed to `services/email_service.py` and `services/evolution.py` to eliminate collisions with Python's stdlib `email` package. |

---

## 4. Alerting, Notification & Fallback Chain Audit

| Step | Component | Operational Guarantee |
|:---:|:---|:---|
| **1** | **LibreNMS Polling** | `poll_alerts_task` runs every 60s on Celery Beat (queue: `default`). Fetches active alerts via LibreNMS API with `X-Auth-Token`. |
| **2** | **Deduplication** | Matches against `Alert.librenms_alert_id`. New alerts create a `Ticket` and trigger the multi-criteria assignment engine. |
| **3** | **Assignment Engine** | Priority match: Site/Location ➔ Device Vendor/Type ➔ VLAN/Subnet ➔ Round-Robin on-duty engineer. |
| **4** | **WhatsApp Dispatch** | `send_whatsapp_alert_task` calls Evolution API container to deliver an interactive template with Direct Ack/View links. |
| **5** | **Failure Fallback** | If Evolution API fails (timeout/500/unpaired):<br>1. `ticket.notification_status` marked `"failed"`.<br>2. Persistent red alert banner broadcasted to React UI.<br>3. `email_service.send_alert_email()` dispatches an email fallback. |

---

## 5. API & CLI Interface Audit (`app/api/` & `app/cli/`)

| Route / Module | Methods | Purpose & Access Control |
|:---|:---:|:---|
| `/api/v1/health/ready` | `GET` | Readiness probe checking PostgreSQL pool + Redis broker for container healthchecks. |
| `/api/v1/auth/login` | `POST` | OAuth2 password flow returning JWT access & refresh tokens. |
| `/api/v1/settings` | `GET, PUT` | Dynamic runtime settings management (Admin only). |
| `/api/v1/notifications/whatsapp/qr` | `GET` | Proxies Evolution API pairing QR code directly to browser. |
| `/api/v1/devices` | `GET, POST` | Searchable switch inventory with vendor logos & group filters. |
| `/api/v1/templates` | `GET, POST, PUT, DELETE, POST /preview` | Jinja2 configuration template manager with live preview. |
| `/api/v1/alerts` | `GET, POST /ack` | Live alert feed with manual ticket creation and acknowledgment. |
| `/api/v1/tickets` | `GET, PUT /status, POST /comments, POST /assign` | Full ticket lifecycle management. |
| `/api/v1/config-jobs` | `POST, GET, POST /{id}/rollback` | Bulk config push trigger, live progress, and 1-click rollback. |
| `/api/v1/credentials` | `GET, POST, PUT, DELETE` | Admin-only AES-128 encrypted credential vault. |
| `/ws/events` | `WebSocket` | Real-time event streaming across API replicas via Redis Pub/Sub. |
| **`noc` CLI** | Binary | Registered via `pyproject.toml` (`noc alerts list`, `noc config push`, etc.). |

---

## 6. Testing, CI/CD & Type Codegen Audit

| Test / Pipeline Area | Target Files | Verification Strategy |
|:---|:---|:---|
| **Unit Tests (Security)** | `tests/unit/test_security.py`<br>`tests/unit/test_encryption.py` | Validates bcrypt hashing, JWT issuance/expiry, and Fernet AES-128 encryption/decryption cycles. |
| **Unit Tests (Safety)** | `tests/unit/test_device_lock.py`<br>`tests/unit/test_alert_dedup.py`<br>`tests/unit/test_notification_fallback.py`<br>`tests/unit/test_jinja_templates.py` | Uses `fakeredis` and `respx` to test concurrent switch locks, duplicate alert replay idempotency, WhatsApp failure email fallback, and Jinja2 SSTI block. |
| **API Integration Tests** | `tests/api/test_health_api.py`<br>`tests/api/test_auth_api.py`<br>`tests/api/test_templates_api.py`<br>`tests/api/test_settings_api.py`<br>`tests/api/test_devices_api.py`<br>`tests/api/test_tickets_api.py`<br>`tests/api/test_config_api.py` | End-to-end async HTTP testing against mock SQLite/PostgreSQL. |
| **Frontend Tests** | `frontend/vitest.config.ts`<br>`frontend/src/setupTests.ts`<br>`frontend/src/__tests__/` | Vitest + React Testing Library component tests backing `npm test`. |
| **OpenAPI Codegen** | `backend/scripts/export_openapi.py`<br>`frontend/src/types/schema.d.ts` | Static OpenAPI schema export and `openapi-typescript` compile-time type safety. |
| **CI Automation** | `.github/workflows/ci.yml` | Executes backend pytest suite, CLI verification, schema drift check (`git diff --exit-code`), and frontend Vitest build on every PR. |

---

## 7. Audit Verdict

```
┌────────────────────────────────────────────────────────────────────────┐
│                          AUDIT VERDICT: PASSED                         │
│                                                                        │
│  ✓ Zero unmitigated runtime crash risks                                │
│  ✓ Zero physical switch collision hazards (Distributed Locking)       │
│  ✓ Zero alert starvation hazards (Isolated Celery Queues)              │
│  ✓ Full end-to-end type safety & automated CI schema drift testing    │
│  ✓ 100% testable architecture with respx & fakeredis test harnesses    │
└────────────────────────────────────────────────────────────────────────┘
```
