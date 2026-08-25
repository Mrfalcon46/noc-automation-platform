# NOC Automation Platform — Project Roadmap & Requirements

---

## Part 1: What You Need Before We Start

### Development Machine (Your Main PC — Windows)

| Software | Version | Why | Install |
|:---|:---|:---|:---|
| **Git** | 2.40+ | Version control | `winget install Git.Git` |
| **Docker Desktop** | 4.30+ | Run containers locally for development | [docker.com/desktop](https://www.docker.com/products/docker-desktop/) |
| **Python** | 3.11+ | Backend development & testing | `winget install Python.Python.3.11` |
| **Node.js** | 20 LTS | Frontend development | `winget install OpenJS.NodeJS.LTS` |
| **VS Code** (or your IDE) | Latest | Code editing | Already using Antigravity IDE ✅ |
| **Postman** or **Bruno** | Latest | API testing (optional) | `winget install Postman.Postman` |

### Production Server (i3-2120 Box)

| Software | Version | Why |
|:---|:---|:---|
| **Ubuntu Server** | 22.04 LTS | Lightweight OS, no GUI overhead |
| **Docker Engine** | 24+ | Container runtime (NOT Docker Desktop) |
| **Docker Compose** | v2.20+ | Multi-container orchestration |
| **Containerlab** | 0.56+ | Virtual switch lab (FRR/cEOS containers) |
| **OpenSSH Server** | Default | Remote access from your dev machine |

> [!TIP]
> You develop on your Windows PC, push to Git, then `git pull` + `docker compose up` on the Ubuntu server. No need to install Python or Node on the server — everything runs inside containers.

### External Accounts & Access (Not Needed Now, Needed at Module 3+)

| Service | When Needed | What You Need |
|:---|:---|:---|
| **LibreNMS instance** | Module 3 | URL + API token (read/write). Can be mocked until then |
| **Virtual switches** | Module 5 | Containerlab + FRR containers (free, no license). Replaces real hardware for testing |
| **Real switches** | Post-deploy | SSH access (IP, username, password). 15-20 switches. Connect when ready |
| **WhatsApp number** | Module 6 | A phone with WhatsApp installed to scan QR. Can be a spare phone |
| **SMTP server** | Module 6 | Gmail app password or any SMTP relay for email fallback |
| **GitHub account** | Module 1 | For repository hosting + CI/CD (free tier is fine) |

---

## Part 2: Hardware Requirements Summary

### Your i3-2120 Server (Tuned Configuration)

```
┌─────────────────────────────────────────────────────┐
│  i3-2120 Server — NOC Platform Deployment           │
├─────────────────────────────────────────────────────┤
│  CPU:     i3-2120 (2C/4T @ 3.3GHz)                 │
│  RAM:     18 GB                                     │
│  Storage: 125 GB SSD                                │
│  OS:      Ubuntu Server 22.04 LTS                   │
│  Network: Ethernet to switch management VLAN        │
│  Targets: 15-20 virtual switches (Containerlab)     │
├─────────────────────────────────────────────────────┤
│  NOC Platform Containers (~1.8 GB):                 │
│    • Postgres 16          (250 MB)                  │
│    • Redis Broker         (256 MB max)              │
│    • Redis Cache          (256 MB max)              │
│    • Evolution API        (250 MB)                  │
│    • FastAPI Backend ×1   (200 MB)                  │
│    • Celery Default ×1    (300 MB, concurrency=2)   │
│    • Celery Config ×1     (200 MB, concurrency=1)   │
│    • Celery Beat          (80 MB)                   │
│    • Nginx Edge           (30 MB)                   │
├─────────────────────────────────────────────────────┤
│  Virtual Switch Lab (~1 GB):                        │
│    • FRR routers ×20      (50 MB each)              │
│    Managed by Containerlab, same Docker network     │
│    Real SSH access — identical to physical switches │
├─────────────────────────────────────────────────────┤
│  Total RAM used:          ~3 GB                     │
│  Free RAM:                ~15 GB                    │
└─────────────────────────────────────────────────────┘
```

### Storage Breakdown

| Item | Size | Notes |
|:---|:---|:---|
| Ubuntu Server OS | ~5 GB | Headless, no GUI |
| Docker Engine + NOC images | ~4 GB | All platform container images |
| Containerlab + FRR images | ~500 MB | Virtual switch images |
| PostgreSQL data | ~500 MB | Grows slowly with config backups |
| Redis data | ~50 MB | Mostly ephemeral cache |
| Application logs | ~1 GB/year | Rotate with logrotate |
| **Total used** | **~12 GB** | **113 GB free** on 125 GB SSD |

---

## Part 3: Project Roadmap

### Overview Timeline

```mermaid
gantt
    title NOC Platform Build Roadmap
    dateFormat  YYYY-MM-DD
    axisFormat  %b %d

    section Foundation
    M1 - Core + Auth          :m1, 2026-08-26, 3d
    M2 - Models + Migrations  :m2, after m1, 2d

    section Data Layer
    M3 - LibreNMS Polling     :m3, after m2, 3d
    M4 - Tickets + Assignment :m4, after m3, 3d

    section Automation
    M5 - Config Push Engine   :m5, after m4, 4d

    section Notifications
    M6 - WhatsApp + Email     :m6, after m5, 2d

    section Frontend
    M7 - React UI + E2E      :m7, after m6, 5d

    section Hardening
    Deploy + Tune             :deploy, after m7, 2d
```

> [!NOTE]
> Estimates assume ~3-4 hours/day of development time. Adjust if working full-time.

---

### Module 1: Core Infrastructure + Auth *(Days 1-3)*

**Goal:** A running FastAPI app with authentication, database, and Redis — the skeleton everything else plugs into.

#### What Gets Built

| File | Purpose |
|:---|:---|
| `backend/Dockerfile` | Unified backend image |
| `backend/pyproject.toml` | Project metadata + CLI entrypoint |
| `backend/requirements.txt` | All Python dependencies |
| `backend/requirements-dev.txt` | Test dependencies |
| `app/__init__.py`, `app/main.py` | FastAPI app setup with lifespan |
| `app/config.py` | Pydantic Settings (env vars) |
| `app/core/database.py` | Dual engine (async + sync) |
| `app/core/security.py` | JWT + bcrypt |
| `app/core/encryption.py` | Fernet credential vault |
| `app/core/cache.py` | Redis client + device locking |
| `app/core/logging.py` | Structured JSON logger |
| `app/celery_app.py` | Celery config with queue routing |
| `app/models/user.py` | User + Role models |
| `app/schemas/user.py` | Pydantic request/response schemas |
| `app/api/deps.py` | Dependency injection (DB session, auth) |
| `app/api/v1/health.py` | Liveness + readiness probes |
| `app/api/v1/auth.py` | Register, login, token refresh |
| `docker-compose.yml` | Postgres + Redis + Backend |
| `.env.example` | Environment variable template |

#### Test Gate ✅
```bash
pytest tests/unit/test_security.py test_encryption.py -v   # Pass
curl http://localhost:8000/api/v1/health                    # {"status": "ok"}
curl -X POST http://localhost:8000/api/v1/auth/register ... # 201 Created
curl -X POST http://localhost:8000/api/v1/auth/login ...    # JWT returned
```

---

### Module 2: Data Models + Alembic Migrations *(Days 4-5)*

**Goal:** All database tables created, migration system working, seed data available.

#### What Gets Built

| File | Purpose |
|:---|:---|
| `app/models/device.py` | Device, DeviceGroup, Credential |
| `app/models/alert.py` | Alert (unique LibreNMS ID), AlertHistory |
| `app/models/ticket.py` | Ticket, TicketComment, TicketAssignment |
| `app/models/engineer.py` | Engineer, Site, AssignmentRule |
| `app/models/config_job.py` | ConfigJob, ConfigTemplate, ConfigBackup, ConfigResult |
| `app/models/setting.py` | AppSetting (dynamic DB config) |
| `app/models/__init__.py` | Imports all models for Alembic discovery |
| `alembic/env.py` | Sync engine migration runner |
| `alembic/versions/001_initial.py` | Auto-generated initial migration |

#### Test Gate ✅
```bash
docker compose up db migration        # migration exits 0
docker compose exec db psql -U noc_admin -d noc_platform -c "\dt"  # All tables listed
```

---

### Module 3: LibreNMS Alert Polling *(Days 6-8)*

**Goal:** Celery Beat polls LibreNMS every 60s, deduplicates alerts, syncs device inventory.

#### What Gets Built

| File | Purpose |
|:---|:---|
| `app/services/librenms.py` | HTTP client for LibreNMS API |
| `app/services/alert_poller.py` | Idempotent alert fetch + dedup |
| `app/services/device_sync.py` | Sync device inventory from LibreNMS |
| `app/tasks/alert_tasks.py` | `poll_alerts` periodic task |
| `app/tasks/device_tasks.py` | `sync_devices` periodic task |
| `app/api/v1/alerts.py` | Alert dashboard API |
| `app/api/v1/devices.py` | Device inventory API |
| `app/schemas/alert.py` | Alert schemas |
| `app/schemas/device.py` | Device schemas |
| `tests/mocks/librenms_mock_server.py` | Fake LibreNMS for testing |

#### Test Gate ✅
```bash
pytest tests/unit/test_alert_dedup.py -v                  # Dedup logic passes
pytest tests/api/test_devices_api.py -v                   # CRUD works with respx mock
# Start full stack with mock LibreNMS → alerts appear in DB after 60s
```

#### External Dependency
- **Mock LibreNMS** (built-in) for development
- **Real LibreNMS** URL + token when ready to connect (can be added later via Settings UI)

---

### Module 4: Ticketing + Engineer Assignment *(Days 9-11)*

**Goal:** Alerts auto-create tickets, tickets get assigned to engineers based on rules.

#### What Gets Built

| File | Purpose |
|:---|:---|
| `app/services/ticket_service.py` | Ticket lifecycle (create, assign, resolve) |
| `app/services/engineer_assignment.py` | Multi-criteria matching engine |
| `app/tasks/alert_tasks.py` | Extended: alert → auto-ticket creation |
| `app/api/v1/tickets.py` | Ticket CRUD + status transitions |
| `app/api/v1/engineers.py` | Engineer roster + CSV import |
| `app/schemas/ticket.py` | Ticket schemas |
| `app/schemas/engineer.py` | Engineer schemas |

#### Test Gate ✅
```bash
pytest tests/unit/test_assignment.py -v                   # Rule matching logic
pytest tests/api/test_tickets_api.py -v                   # Full lifecycle
# Manual: alert appears → ticket created → assigned to correct engineer
```

---

### Module 5: Config Push Engine + Virtual Switch Lab *(Days 12-15)*

**Goal:** Jinja2 templates rendered, pushed to virtual switches via Netmiko/Nornir, backups saved to DB. Containerlab provides 15-20 SSH-accessible virtual switches for real end-to-end testing.

#### What Gets Built

| File | Purpose |
|:---|:---|
| `app/core/templating.py` | SandboxedEnvironment (RCE prevention) |
| `app/services/config_pusher.py` | Netmiko/Nornir push with Redis locks |
| `app/services/config_backup.py` | Pre-push backup + DB storage |
| `app/tasks/config_tasks.py` | Async config push jobs |
| `app/api/v1/templates.py` | Template CRUD + preview |
| `app/api/v1/config_jobs.py` | Job trigger + rollback |
| `app/api/v1/credentials.py` | Encrypted vault management |
| `app/core/websocket.py` | Live push progress via WebSocket |
| `app/api/v1/ws.py` | WebSocket endpoint |
| `app/schemas/config_job.py` | Config schemas |
| `switch-lab.yml` | Containerlab topology (20 FRR virtual switches) |

#### Virtual Switch Lab Setup (Containerlab)

```bash
# Install Containerlab on Ubuntu Server (one-time)
bash -c "$(curl -sL https://get.containerlab.dev)"
```

```yaml
# switch-lab.yml — Virtual switch topology
name: noc-test-lab
topology:
  nodes:
    sw-core-01:
      kind: linux
      image: frrouting/frr:v8.5.0
      exec:
        - ip addr add 10.10.10.1/24 dev eth1
    sw-core-02:
      kind: linux
      image: frrouting/frr:v8.5.0
      exec:
        - ip addr add 10.10.10.2/24 dev eth1
    sw-access-01:
      kind: linux
      image: frrouting/frr:v8.5.0
      exec:
        - ip addr add 10.10.10.11/24 dev eth1
    sw-access-02:
      kind: linux
      image: frrouting/frr:v8.5.0
      exec:
        - ip addr add 10.10.10.12/24 dev eth1
    sw-access-03:
      kind: linux
      image: frrouting/frr:v8.5.0
      exec:
        - ip addr add 10.10.10.13/24 dev eth1
    # ... repeat up to sw-access-20
  links:
    - endpoints: ["sw-core-01:eth1", "sw-core-02:eth1"]
    - endpoints: ["sw-core-01:eth2", "sw-access-01:eth1"]
    - endpoints: ["sw-core-01:eth3", "sw-access-02:eth1"]
    - endpoints: ["sw-core-02:eth2", "sw-access-03:eth1"]
```

```bash
# Deploy the virtual switch lab
sudo containerlab deploy -t switch-lab.yml

# Verify switches are reachable via SSH
ssh admin@clab-noc-test-lab-sw-core-01

# List all running virtual switches
sudo containerlab inspect -t switch-lab.yml

# Destroy the lab when done
sudo containerlab destroy -t switch-lab.yml
```

> [!TIP]
> Containerlab switches run on the same Docker network as the NOC platform. Your backend pushes configs to them via SSH — **identical code path as real switches**. When you later connect physical hardware, zero code changes are needed.

#### Test Gate ✅
```bash
# Automated tests
pytest tests/unit/test_jinja_templates.py -v              # Sandbox blocks RCE
pytest tests/unit/test_device_lock.py -v                  # Redis lock works
pytest tests/api/test_config_api.py -v                    # Job creation + status

# Live test with virtual switches
sudo containerlab deploy -t switch-lab.yml                # Start 20 virtual switches
curl -X POST http://localhost:8000/api/v1/config-jobs \   # Push config via API
  -H "Authorization: Bearer $TOKEN" \
  -d '{"template_id": 1, "device_ids": [1,2,3]}'
# Verify: config applied on virtual switch + backup saved in DB
```

#### Test Progression

| Phase | Method | What It Proves |
|:---|:---|:---|
| Unit tests | Monkeypatched Netmiko | Template rendering, lock logic, API contracts |
| Containerlab (virtual) | Real SSH to FRR containers | Full SSH lifecycle, config applied, backup captured |
| Production (physical) | Real SSH to Cisco/Arista/HP | Same code, real hardware — zero changes needed |

---

### Module 6: WhatsApp + Email Notifications *(Days 16-17)*

**Goal:** Tickets trigger WhatsApp messages, with email fallback if WhatsApp is down.

#### What Gets Built

| File | Purpose |
|:---|:---|
| `app/services/evolution.py` | Evolution API client (QR + messaging) |
| `app/services/email_service.py` | SMTP email fallback |
| `app/tasks/notification_tasks.py` | Send notification (WhatsApp → Email fallback) |
| `app/api/v1/notifications.py` | QR code proxy + gateway status |
| `app/api/v1/settings.py` | Dynamic AppSetting CRUD |
| `app/schemas/setting.py` | Settings schemas |

#### Test Gate ✅
```bash
pytest tests/unit/test_notification_fallback.py -v        # Fallback logic
pytest tests/api/test_settings_api.py -v                  # Settings CRUD
# Manual: open /api/v1/notifications/qr in browser → see QR code
# Manual: stop whatsapp-gateway → trigger notification → email sent
```

#### External Dependency
- **Evolution API** container (already in docker-compose)
- **Spare phone with WhatsApp** for QR scan (optional, can test without)
- **Gmail app password** or SMTP relay for email fallback

---

### Module 7: React Frontend + E2E *(Days 18-22)*

**Goal:** Full UI with dashboard, alert feed, ticket management, config wizard, and settings.

#### What Gets Built

| Component | Pages/Features |
|:---|:---|
| `frontend/` scaffold | Vite + React + TypeScript |
| Layout shell | Sidebar, header, dark mode |
| Dashboard | Stat cards, alert trend chart, failure banner |
| Alerts page | Real-time feed, acknowledge button |
| Tickets page | Status tabs, timeline, comments |
| Devices page | Searchable inventory, vendor logos |
| Config wizard | 4-step: select devices → pick template → set variables → push |
| Templates page | Jinja2 editor, variable tester |
| Engineers page | Roster table, rule mapper, CSV import |
| Settings page | LibreNMS config, polling intervals, WhatsApp QR modal |
| Credentials page | Encrypted vault (admin only) |
| WebSocket hook | Live event feed |
| Nginx config | SPA routing + API proxy |
| Playwright tests | Login flow, ticket lifecycle, config push E2E |

#### Test Gate ✅
```bash
cd frontend && npm test -- --run                          # Component tests pass
npm run build                                              # Production build succeeds
docker compose -f docker-compose.test.yml run e2e-runner  # Playwright E2E pass
# Manual: open http://server-ip → full UI works end-to-end
```

---

### Deployment & Tuning *(Days 23-24)*

| Task | Details |
|:---|:---|
| Install Ubuntu Server on i3 box | Headless, SSH access |
| Install Docker Engine + Compose | `apt install docker.io docker-compose-v2` |
| Clone repo, copy `.env` | `git clone` + configure `.env` from `.env.example` |
| `docker compose up -d` | Full stack starts |
| Connect real LibreNMS | Update `LIBRENMS_URL` in Settings UI |
| Add real switch credentials | Via Credentials vault in UI |
| Scan WhatsApp QR | Via Settings → WhatsApp tab |
| Test config push to 1 switch | Validate before bulk |
| Bulk push to 15-20 switches | Monitor via WebSocket live feed |

---

## Part 4: Dependency Chain

What blocks what — you can't skip ahead:

```mermaid
graph TD
    PREREQ["🔧 Prerequisites<br/>Git, Docker, Python, Node"] --> M1
    M1["M1: Core + Auth<br/>FastAPI, DB, Redis, JWT"] --> M2
    M2["M2: Models + Alembic<br/>All tables, migrations"] --> M3
    M2 --> M4
    M2 --> M5
    M3["M3: LibreNMS Polling<br/>Alert fetch, device sync"] --> M4
    M4["M4: Tickets + Assignment<br/>Auto-ticketing, rules"] --> M6
    M5["M5: Config Push<br/>Netmiko, Jinja2, backups"] --> M6
    M6["M6: Notifications<br/>WhatsApp + Email"] --> M7
    M7["M7: React Frontend<br/>Full UI + E2E"]
    M7 --> DEPLOY["🚀 Deploy to i3 Server"]

    style PREREQ fill:#6b7280,color:#fff,stroke:none
    style M1 fill:#22c55e,color:#fff,stroke:none
    style M2 fill:#22c55e,color:#fff,stroke:none
    style M3 fill:#3b82f6,color:#fff,stroke:none
    style M4 fill:#3b82f6,color:#fff,stroke:none
    style M5 fill:#f59e0b,color:#fff,stroke:none
    style M6 fill:#f59e0b,color:#fff,stroke:none
    style M7 fill:#ef4444,color:#fff,stroke:none
    style DEPLOY fill:#8b5cf6,color:#fff,stroke:none
```

> [!IMPORTANT]
> **M3, M4, and M5 can partially overlap** after M2 is done (they share the same models but different services). However, M6 needs both M4 and M5 because notifications trigger from tickets and config job results.

---

## Part 5: Pre-Flight Checklist (Before Starting Module 1)

Run these on your **development machine** (Windows PC) to confirm everything is ready:

```powershell
# Check Git
git --version           # Should be 2.40+

# Check Python
python --version        # Should be 3.11+

# Check Node
node --version          # Should be 20+
npm --version           # Should be 10+

# Check Docker
docker --version        # Should be 24+
docker compose version  # Should be v2.20+

# Verify Docker is running
docker run hello-world  # Should print "Hello from Docker!"
```

All pass? **We're ready to build Module 1.**

---

## Quick Reference Card

| Item | Detail |
|:---|:---|
| **Total modules** | 7 + deployment |
| **Estimated build time** | ~24 working days (~3-4 hrs/day) |
| **Dev machine** | Your Windows PC |
| **Production server** | i3-2120, 18GB RAM, 125GB SSD, Ubuntu Server |
| **Target switches** | 15-20 for testing |
| **External services** | LibreNMS (mocked initially), WhatsApp (optional), SMTP |
| **Cost** | $0 — all open-source software |
