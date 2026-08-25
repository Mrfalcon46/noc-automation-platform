# NOC Automation Platform — Implementation Plan (Production Hardened & Audited)

A full-stack Network Operations Center automation platform integrating with **LibreNMS** for alert management, automated ticketing with WhatsApp notifications, and multi-vendor bulk switch configuration with config backup/rollback.

---

## Architectural Contracts & Guarantees (Audit Matrix)

| Contract | Domain | Guarantee & Implementation Details |
|:---|:---|:---|
| **C1** | **Edge & Nginx Gateway** | Dynamic DNS resolution (`resolver 127.0.0.11 valid=10s ipv6=off;`) with variable upstream `set $backend_upstream http://backend:8000;`. WebSocket upgrade headers with `proxy_read_timeout 86400s;`. Serves React SPA on port 80/443 with zero CORS overhead. |
| **C2** | **Dual Database Engine** | `core/database.py` provides `async_engine` + `AsyncSessionLocal` (`asyncpg`) for FastAPI REST/WS endpoints, and `sync_engine` + `SessionLocal` (`psycopg2-binary`) for Celery workers, CLI, and Alembic. Hooked `@worker_process_init.connect` to call `sync_engine.dispose()`. |
| **C3** | **Queue Starvation Isolation** | Celery task routes (`app.tasks.config_tasks.*` ➔ `config` queue; `*` ➔ `default` queue). `celery-worker-default` (`-Q default -c 4`) handles 60s alert polling and notifications uninterrupted while `celery-worker-config` (`-Q config -c 2`) processes bulk switch Netmiko/Nornir jobs. |
| **C4** | **Hardware Execution Safety** | `visibility_timeout = 21600` (6 hours), `task_acks_late = True`, `task_reject_on_worker_lost = True`. Distributed Redis lock (`SET lock:device:{id} {job_id} NX EX 3600`) blocks concurrent switch sessions. |
| **C5** | **Type Safety & CI Drift Check** | `backend/scripts/export_openapi.py` exports `openapi.json`. `frontend/package.json` codegen compiles `src/types/schema.d.ts`. `.github/workflows/ci.yml` validates schema drift (`git diff --exit-code`). |
| **C6** | **Jinja2 Sandboxed Execution** | `core/templating.py` wraps `jinja2.sandbox.SandboxedEnvironment` to prevent template injection / RCE (`__class__`, `__mro__`). Tested in `test_jinja_templates.py`. |
| **C7** | **System CLI Packaging** | `backend/pyproject.toml` defines `[project.scripts] noc = "app.cli.entrypoint:cli"`. `Dockerfile` runs `pip install -e .` for native terminal binary availability. |
| **C8** | **WhatsApp Gateway & Fallback** | Free Evolution API v2.1.2 container with persistent `evolution_instances` volume. Notification failures mark `ticket.notification_status = "failed"` and trigger `email_service.py` SMTP fallback. |
| **C9** | **Dynamic DB Settings Subsystem** | `AppSetting` model stores runtime settings (LibreNMS token, polling intervals), cached in `core/cache.py`. `api/v1/settings.py` and `api/v1/notifications.py` proxy Evolution API QR pairing. |
| **C10** | **Single Source Config Backups** | Switch configurations are stored exclusively in PostgreSQL (`config_backups.config_text`). Guarantees transactional consistency, SQL diffing, and zero volume sync bugs across workers during rollback. |
| **C11** | **Migration Init-Container** | Dedicated one-off `migration` service in `docker-compose.yml` (`restart: "no"`, `command: alembic upgrade head`). Backend and workers wait on `condition: service_completed_successfully`. |

---

## Continuous Integration Pipeline (`.github/workflows/ci.yml`)

```yaml
name: NOC Platform CI

on:
  push:
    branches: [ main, develop ]
  pull_request:
    branches: [ main ]

jobs:
  backend-tests:
    name: Backend Unit & API Tests
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_DB: noc_test
          POSTGRES_USER: noc_test
          POSTGRES_PASSWORD: noc_test_pass
        ports:
          - 5432:5432
        options: --health-cmd pg_isready --health-interval 10s --health-timeout 5s --health-retries 5

    steps:
      - uses: actions/checkout@v4

      - name: Set up Python 3.11
        uses: actions/setup-python@v5
        with:
          python-version: "3.11"
          cache: "pip"

      - name: Install Dependencies & CLI
        run: |
          cd backend
          pip install --upgrade pip
          pip install -r requirements.txt
          pip install -r requirements-dev.txt
          pip install -e .

      - name: Run Backend Pytest Suite
        env:
          DATABASE_ASYNC_URL: postgresql+asyncpg://noc_test:noc_test_pass@localhost:5432/noc_test
          DATABASE_SYNC_URL: postgresql://noc_test:noc_test_pass@localhost:5432/noc_test
          CELERY_BROKER_URL: redis://localhost:6379/0
          CACHE_REDIS_URL: redis://localhost:6379/0
          SECRET_KEY: test_secret_key_minimum_32_characters_long
          ENCRYPTION_KEY: dGhpcy1pcy1hLXBsYWNlaG9sZGVyLWtleS0zMmJ5dGVzPT0=
        run: |
          cd backend
          pytest tests/ -v --cov=app

      - name: Verify CLI Binary Installation
        run: |
          noc --help

      - name: Export OpenAPI Schema
        run: |
          cd backend
          python scripts/export_openapi.py

      - name: Upload OpenAPI Artifact
        uses: actions/upload-artifact@v4
        with:
          name: openapi-schema
          path: backend/openapi.json

  frontend-tests:
    name: Frontend Tests & Schema Drift Check
    runs-on: ubuntu-latest
    needs: backend-tests

    steps:
      - uses: actions/checkout@v4

      - name: Set up Node.js 20
        uses: actions/setup-node@v4
        with:
          node-version: 20
          cache: "npm"
          cache-dependency-path: frontend/package-lock.json

      - name: Download OpenAPI Schema
        uses: actions/download-artifact@v4
        with:
          name: openapi-schema
          path: backend

      - name: Install Frontend Dependencies
        run: |
          cd frontend
          npm ci

      - name: Verify TypeScript Schema Drift (Contract C5)
        run: |
          cd frontend
          npm run codegen
          git diff --exit-code src/types/schema.d.ts || (echo "Error: OpenAPI schema drift detected! Run 'npm run codegen' and commit schema.d.ts" && exit 1)

      - name: Run Vitest Suite & Build
        run: |
          cd frontend
          npm test -- --run
          npm run build
```

---

## Production Docker Compose (`docker-compose.yml`)

```yaml
services:
  # Relational Database
  db:
    image: postgres:16-alpine
    container_name: noc_postgres
    restart: unless-stopped
    environment:
      POSTGRES_DB: ${DB_NAME:-noc_platform}
      POSTGRES_USER: ${DB_USER:-noc_admin}
      POSTGRES_PASSWORD: ${DB_PASSWORD:-noc_secure_pass_2026}
    volumes:
      - pgdata:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ${DB_USER:-noc_admin} -d ${DB_NAME:-noc_platform}"]
      interval: 10s
      timeout: 5s
      retries: 5
    networks:
      - noc_net

  # Dedicated Broker for Celery Queue (Zero task loss policy)
  redis-broker:
    image: redis:7-alpine
    container_name: noc_redis_broker
    restart: unless-stopped
    command: redis-server --maxmemory 256mb --maxmemory-policy noeviction
    volumes:
      - redis_broker_data:/data
    networks:
      - noc_net

  # Dedicated Cache for App Data, UI, & WebSockets (Safe eviction policy)
  redis-cache:
    image: redis:7-alpine
    container_name: noc_redis_cache
    restart: unless-stopped
    command: redis-server --maxmemory 256mb --maxmemory-policy allkeys-lru
    networks:
      - noc_net

  # Free Self-Hosted WhatsApp Gateway (Evolution API)
  whatsapp-gateway:
    image: evoapicloud/evolution-api:v2.1.2
    container_name: noc_whatsapp_gateway
    restart: unless-stopped
    environment:
      - SERVER_PORT=8080
      - DATABASE_PROVIDER=postgresql
      - DATABASE_CONNECTION_URI=postgresql://${DB_USER:-noc_admin}:${DB_PASSWORD:-noc_secure_pass_2026}@db:5432/${DB_NAME:-noc_platform}
      - REDIS_URI=redis://redis-cache:6379/1
      - AUTHENTICATION_API_KEY=${WHATSAPP_GATEWAY_KEY:-noc_gateway_secret_key}
    volumes:
      - evolution_instances:/evolution/instances
    depends_on:
      db:
        condition: service_healthy
      redis-cache:
        condition: service_started
    networks:
      - noc_net

  # One-off Database Migration Service (Runs once on boot, avoids multi-replica collisions)
  migration:
    build:
      context: ./backend
      dockerfile: Dockerfile
    image: noc_backend:latest
    container_name: noc_migration
    restart: "no"
    command: alembic upgrade head
    env_file: .env
    depends_on:
      db:
        condition: service_healthy
    networks:
      - noc_net

  # FastAPI Backend (Single Uvicorn process per replica)
  backend:
    image: noc_backend:latest
    restart: unless-stopped
    command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --loop uvloop
    env_file: .env
    depends_on:
      db:
        condition: service_healthy
      migration:
        condition: service_completed_successfully
      redis-broker:
        condition: service_started
      redis-cache:
        condition: service_started
    deploy:
      replicas: 2
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8000/api/v1/health/ready"]
      interval: 15s
      timeout: 5s
      retries: 3
    networks:
      - noc_net

  # Celery Worker 1: Default Queue (Fast alerts, tickets, sync, WhatsApp/Email)
  celery-worker-default:
    image: noc_backend:latest
    container_name: noc_celery_worker_default
    restart: unless-stopped
    command: celery -A app.celery_app worker -Q default --loglevel=info --concurrency=4
    env_file: .env
    depends_on:
      db:
        condition: service_healthy
      migration:
        condition: service_completed_successfully
      redis-broker:
        condition: service_started
      redis-cache:
        condition: service_started
    networks:
      - noc_net

  # Celery Worker 2: Config Queue (Heavy switch automation, isolated from alerts)
  celery-worker-config:
    image: noc_backend:latest
    container_name: noc_celery_worker_config
    restart: unless-stopped
    command: celery -A app.celery_app worker -Q config --loglevel=info --concurrency=2
    env_file: .env
    depends_on:
      db:
        condition: service_healthy
      migration:
        condition: service_completed_successfully
      redis-broker:
        condition: service_started
      redis-cache:
        condition: service_started
    networks:
      - noc_net

  # Celery Beat Scheduler (Persistent schedule storage)
  celery-beat:
    image: noc_backend:latest
    container_name: noc_celery_beat
    restart: unless-stopped
    command: celery -A app.celery_app beat --loglevel=info --schedule=/var/run/celery/celerybeat-schedule
    volumes:
      - celery_beat_data:/var/run/celery
    env_file: .env
    depends_on:
      db:
        condition: service_healthy
      migration:
        condition: service_completed_successfully
      redis-broker:
        condition: service_started
    networks:
      - noc_net

  # Multi-stage Edge Proxy & Frontend Gateway
  edge:
    build:
      context: ./frontend
      dockerfile: Dockerfile
    container_name: noc_edge_gateway
    restart: unless-stopped
    ports:
      - "80:80"
      - "443:443"
    depends_on:
      - backend
    networks:
      - noc_net

volumes:
  pgdata:
  redis_broker_data:
  celery_beat_data:
  evolution_instances:

networks:
  noc_net:
    driver: bridge
```

---

## Finalized Project File Tree

```
Automation/
├── .gitignore                         # Strict exclusion for .env, *.key, node_modules, etc.
├── .github/
│   └── workflows/
│       └── ci.yml                     # Tests + schema drift check (see contract C5)
├── docker-compose.yml                 # Production orchestration with dual workers & gateway
├── .env.example                       # Environment variables template
├── README.md                          # Architecture & setup guide
├── docs/                              # Dedicated documentation & architecture folder
│   ├── MASTER_IMPLEMENTATION_PLAN.md
│   ├── AUDIT_REPORT.md
│   ├── RISK_ASSESSMENT_MATRIX.md
│   ├── SOFTWARE_ARCHITECTURE.md
│   ├── RESOURCE_REQUIREMENTS.md
│   └── CONFIG_WIZARD_SPEC.md
├── backend/
│   ├── Dockerfile                     # Unified backend image with pip install -e . (see contract C7)
│   ├── .dockerignore                  # Clean build context
│   ├── pyproject.toml                 # [project.scripts] noc = "app.cli.entrypoint:cli"
│   ├── requirements.txt               # Production dependencies (asyncpg, psycopg2-binary, etc.)
│   ├── requirements-dev.txt           # Testing dependencies (pytest, respx, fakeredis, etc.)
│   ├── alembic.ini                    # Alembic configuration
│   ├── alembic/
│   │   ├── env.py                     # Synchronous runner using sync_engine
│   │   ├── script.py.mako
│   │   └── versions/
│   │       └── .gitkeep               # Preserves empty migrations directory in Git
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                    # FastAPI application setup & lifecycle
│   │   ├── celery_app.py              # Task routes (default/config), reliability quartet
│   │   ├── config.py                  # Pydantic Settings configuration
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   ├── database.py            # Dual Engine (async_engine + sync_engine)
│   │   │   ├── security.py            # JWT tokens & bcrypt password hashing
│   │   │   ├── encryption.py          # Fernet AES-128 credential vault
│   │   │   ├── templating.py          # SandboxedEnvironment (RCE prevention)
│   │   │   ├── logging.py             # Structured JSON logger & middleware
│   │   │   ├── cache.py               # Redis-cache client & per-device locking
│   │   │   └── websocket.py           # Redis Pub/Sub WebSocket manager
│   │   ├── models/
│   │   │   ├── __init__.py            # Imports all models & Base for Alembic
│   │   │   ├── user.py                # User & Role models
│   │   │   ├── setting.py             # AppSetting dynamic DB model
│   │   │   ├── device.py              # Device, DeviceGroup, Credential
│   │   │   ├── alert.py               # Alert (UNIQUE librenms_alert_id), AlertHistory
│   │   │   ├── ticket.py              # Ticket, TicketComment, TicketAssignment
│   │   │   ├── engineer.py            # Engineer, Site, AssignmentRule
│   │   │   └── config_job.py          # ConfigJob, ConfigTemplate, ConfigBackup, ConfigResult
│   │   ├── schemas/
│   │   │   ├── __init__.py
│   │   │   ├── user.py
│   │   │   ├── setting.py
│   │   │   ├── device.py
│   │   │   ├── alert.py
│   │   │   ├── ticket.py
│   │   │   ├── engineer.py
│   │   │   └── config_job.py
│   │   ├── services/                  # PURE BUSINESS LOGIC (Session-agnostic)
│   │   │   ├── __init__.py
│   │   │   ├── librenms.py            # LibreNMS API client
│   │   │   ├── alert_poller.py        # Idempotent alert fetching & deduplication
│   │   │   ├── ticket_service.py      # Ticket lifecycle & atomic creation
│   │   │   ├── engineer_assignment.py # Multi-criteria assignment engine
│   │   │   ├── evolution.py           # Evolution API client (QR & WhatsApp messaging)
│   │   │   ├── email_service.py       # SMTP email fallback service
│   │   │   ├── config_pusher.py       # Netmiko / Nornir push logic with Redis device locks
│   │   │   ├── config_backup.py       # Switch config backup routines (saves to DB)
│   │   │   └── device_sync.py         # LibreNMS inventory synchronizer
│   │   ├── tasks/                     # CELERY TASK WRAPPERS (Uses sync SessionLocal)
│   │   │   ├── __init__.py            # Explicitly exports all task modules
│   │   │   ├── alert_tasks.py         # Queue: default (runs every 60s)
│   │   │   ├── config_tasks.py        # Queue: config (isolated switch automation)
│   │   │   ├── device_tasks.py        # Queue: default (syncs inventory)
│   │   │   └── notification_tasks.py  # Queue: default (WhatsApp dispatch + Email fallback)
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   ├── deps.py                # get_db (AsyncSession), get_current_user, require_role
│   │   │   └── v1/
│   │   │       ├── __init__.py
│   │   │       ├── router.py          # Aggregate API router
│   │   │       ├── health.py          # Liveness (/health) & Readiness (/health/ready)
│   │   │       ├── auth.py            # Login, register, token refresh
│   │   │       ├── users.py           # User management
│   │   │       ├── settings.py        # Dynamic AppSetting CRUD
│   │   │       ├── notifications.py   # WhatsApp QR proxy (/qr) & gateway status
│   │   │       ├── devices.py         # Device inventory & grouping
│   │   │       ├── templates.py       # ConfigTemplate CRUD & preview
│   │   │       ├── alerts.py          # Alert dashboard
│   │   │       ├── tickets.py         # Ticket CRUD & status transitions
│   │   │       ├── engineers.py       # Engineer roster & CSV import
│   │   │       ├── config_jobs.py     # Config push job triggers & rollback
│   │   │       ├── credentials.py     # Encrypted vault management
│   │   │       ├── dashboard.py       # Metric aggregation endpoints
│   │   │       └── ws.py              # WebSocket endpoint (/ws/events)
│   │   └── cli/
│   │       ├── __init__.py
│   │       ├── entrypoint.py          # Click root entrypoint (`noc`)
│   │       └── commands/
│   │           ├── __init__.py
│   │           ├── alerts.py          # noc alerts list/ack
│   │           ├── configs.py         # noc config push/backup/rollback
│   │           ├── devices.py         # noc devices list/sync
│   │           └── tickets.py         # noc tickets list/assign
│   ├── scripts/
│   │   └── export_openapi.py          # Dumps app.openapi() to a file — no running server needed
│   └── tests/                         # COMPLETE TESTING SUITE
│       ├── __init__.py
│       ├── conftest.py                # Async client, DB fixtures, mock Netmiko, respx mocks
│       ├── unit/
│       │   ├── __init__.py
│       │   ├── test_security.py       # Password hashing & JWT tests
│       │   ├── test_encryption.py     # Credential vault encryption/decryption
│       │   ├── test_assignment.py     # Engineer assignment rule matching
│       │   ├── test_device_lock.py    # Per-device concurrent lock assertions
│       │   ├── test_alert_dedup.py    # Alert deduplication & idempotent ticketing
│       │   ├── test_notification_fallback.py # WhatsApp error -> email fallback assertion
│       │   └── test_jinja_templates.py# SandboxedEnvironment RCE block assertions
│       └── api/
│           ├── __init__.py
│           ├── test_health_api.py     # Liveness & readiness probes
│           ├── test_auth_api.py       # Login & RBAC integration tests
│           ├── test_templates_api.py  # ConfigTemplate CRUD integration tests
│           ├── test_settings_api.py   # AppSetting dynamic update tests
│           ├── test_devices_api.py    # Device inventory endpoints
│           ├── test_tickets_api.py    # Ticket lifecycle endpoints
│           └── test_config_api.py     # Config push initiation endpoints
└── frontend/
    ├── Dockerfile                     # Multi-stage build (Node build → Nginx run)
    ├── .dockerignore                  # Clean frontend build context
    ├── nginx.conf                     # SPA serving + API/WS proxy (see contract C1)
    ├── package.json                    # + "codegen" script (see contract C5)
    ├── tsconfig.json
    ├── vite.config.ts
    ├── vitest.config.ts               # Vitest + jsdom (backs `npm test`)
    ├── index.html
    ├── public/                        # Static assets & favicon
    └── src/
        ├── main.tsx
        ├── App.tsx
        ├── setupTests.ts              # Testing Library matchers & global mocks
        ├── api/                       # Axios client with JWT interceptor
        ├── components/
        │   ├── layout/                # Sidebar, Header, Shell
        │   ├── dashboard/             # Stat cards, Recharts trend & donut, failure banner
        │   ├── alerts/                # Real-time alert feed & action buttons
        │   ├── tickets/               # Status tabs, timeline drawer, comments
        │   ├── devices/               # Searchable inventory with vendor logos
        │   ├── config/                # 4-step wizard, Raw CLI editor, live progress
        │   ├── templates/             # Jinja2 template browser, editor, variable tester
        │   ├── engineers/             # Roster table, rule mapper, CSV import
        │   ├── credentials/           # Encrypted vault UI (Admin only)
        │   ├── settings/              # Settings form + WhatsApp QR pairing modal
        │   └── common/                # Glassmorphism panels, badges, modal dialogs
        ├── __tests__/                 # Component tests (Vitest + Testing Library)
        ├── hooks/                     # useAuth, useWebSocket, useApi
        ├── contexts/                  # AuthContext, NotificationContext
        ├── pages/                     # Routed view components
        ├── utils/                     # Formatting helpers & validators
        └── types/                     # schema.d.ts (generated & committed) + hand-written types
```
