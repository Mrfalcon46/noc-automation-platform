# 🚀 NOC Automation & Network Incident Orchestration Platform

An enterprise-grade, automated Network Operations Center (NOC) platform that integrates **LibreNMS** network telemetry, automated incident ticketing, multi-criteria engineer assignment, **WhatsApp Evolution API** incident notification & 2-way ACK webhooks, and safe **Netmiko/Nornir** switch configuration automation with pre-change backup snapshots.

---

## 🏗️ Architectural Overview

```
 ┌─────────────────────────────────────────────────────────────────────────────┐
 │                         NOC Edge Gateway (Nginx :80)                        │
 └───────────────────────┬─────────────────────────────┬───────────────────────┘
                         │                             │
               ┌─────────▼─────────┐         ┌─────────▼─────────┐
               │ React + Vite SPA  │         │ FastAPI REST / WS │
               │ (Dark Mode UI)    │         │ (Async Core)      │
               └───────────────────┘         └─────────┬─────────┘
                                                       │
                         ┌─────────────────────────────┼─────────────────────────────┐
                         │                             │                             │
               ┌─────────▼─────────┐         ┌─────────▼─────────┐         ┌─────────▼─────────┐
               │ Celery Default    │         │ Celery Config     │         │ Evolution API     │
               │ (Alerts & Notify) │         │ (Isolated Queue)  │         │ (WhatsApp QR)     │
               └─────────┬─────────┘         └─────────┬─────────┘         └───────────────────┘
                         │                             │
                         └──────────────┬──────────────┘
                                        │
                         ┌──────────────▼──────────────┐
                         │ PostgreSQL 16 & Redis 7     │
                         └─────────────────────────────┘
```

---

## ✨ Key Features

* **Multi-Vendor Switch Automation**: Netmiko SSH driver with support for Cisco IOS, NX-OS, Arista EOS, Juniper Junos, HP ProCurve, and Linux/FRR.
* **Pre-Change Running-Config Snapshots (Contract C10)**: Automated `show running-config` capture before applying any changes.
* **Per-Device Atomic Redis Mutex (Contract C5)**: Prevents conflicting concurrent configuration pushes to the same switch.
* **LibreNMS Idempotent Poller & Alert Deduplication (Contract C4)**: Real-time telemetry ingestion with immutable state transition history logs.
* **Automated Ticketing & Engineer Assignment**: Priority escalation (P1/P2/P3), skill/vendor/site rule matching, on-call fallback, and workload balancing.
* **WhatsApp Notification Gateway (Option 1 - Self-Hosted Evolution API)**: Structured Markdown incident notification cards with 2-way interactive commands (`ACK <TICKET>`, `PROG <TICKET>`, `RESOLVE <TICKET>`).
* **Modern Dark-Mode Frontend**: Glassmorphism aesthetic, live terminal log streaming, and 4-step configuration push wizard.
* **Virtual Switch Simulation Lab**: 3-switch FRRouting spine-leaf topology in Docker (`sw-spine-01`, `sw-leaf-01`, `sw-leaf-02`) for zero-hardware testing.

---

## 🚀 Quick Start Deployment

### Prerequisites
* Docker Engine 24+ & Docker Compose v2+
* Git

### 1. Clone & Configure
```bash
git clone https://github.com/<your-username>/noc-automation-platform.git
cd noc-automation-platform
cp .env.example .env
```

### 2. Single-Command Launch (Linux / Ubuntu Server)
```bash
chmod +x start_noc.sh
./start_noc.sh
```

### 3. Single-Command Launch (Windows)
```cmd
start_noc.bat
```

---

## 🌐 Access Points

| Service | URL | Description |
|:---|:---|:---|
| **Web Console** | `http://<server-ip>` | React Dark Mode NOC Dashboard |
| **API Documentation** | `http://<server-ip>/api/docs` | Interactive Swagger OpenAPI Docs |
| **WhatsApp Gateway** | *Internal Only* | Isolated internal microservice paired securely via Web Console |

### 🔐 Secure First-Time Setup
Default credentials are **not** shipped with the platform. To create your administrator account:

**Option 1: Interactive CLI Provisioning (Recommended)**
```bash
python backend/scripts/create_admin.py
```
Or with explicit parameters:
```bash
python backend/scripts/create_admin.py --email admin@yourdomain.com --password "YourStrongP@ssw0rd!"
```

**Option 2: Automatic Seed via Environment Variable**
Set the administrator credentials in your `.env` file before launching:
```bash
INITIAL_ADMIN_EMAIL=admin@yourdomain.com
INITIAL_ADMIN_PASSWORD="YourStrongP@ssw0rd!"
```

> 🔒 **Password Complexity Requirement**: Minimum 8 characters, at least one letter, and at least one digit. Passwords are hashed using bcrypt with auto-generated per-user salts.

---

## 🔒 Security Hardening (production checklist)

| Control | Detail |
|:---|:---|
| **Required secrets** | `SECRET_KEY` + `ENCRYPTION_KEY` are validated at startup; weak/placeholder values abort boot. Launchers auto-generate strong keys into `.env` on first run (`scripts/generate_secrets.py`). |
| **Sandboxed templating** | Config templates render inside `jinja2.sandbox.SandboxedEnvironment` — template injection / RCE payloads are blocked and covered by regression tests. |
| **No self-service admin** | `/auth/register` always creates a `viewer`; role changes are an admin operation. |
| **Webhook authentication** | Inbound WhatsApp webhooks require the `X-Webhook-Secret` header (set `WEBHOOK_SECRET`, falls back to the Evolution API key). |
| **Login rate limiting** | Redis-backed throttle per IP+email (`LOGIN_RATE_LIMIT_PER_MINUTE`). |
| **Locked CORS** | Explicit allow-list via `CORS_ORIGINS` — no wildcard origins with credentials. |
| **Token revocation** | `POST /api/v1/auth/logout` bumps the user's `token_version`, instantly invalidating every issued JWT. |
| **Encrypted credential vault** | Admin-only CRUD at `/api/v1/credentials`; secrets Fernet-encrypted at rest and never returned by the API. |
| **Security headers** | Nginx adds CSP, HSTS, X-Frame-Options, nosniff, Referrer-Policy and Permissions-Policy. |

---

## 🔬 Virtual Switch Lab (Containerlab / FRR)

To test configuration automation against virtual switches locally:
```bash
# 1. Start virtual switch topology
docker compose -f lab/docker-compose.lab.yml up -d

# 2. Seed virtual switches into platform inventory
python lab/seed_lab_devices.py
```

---

## 🧪 Running Automated Tests

```bash
# Backend — unit + API integration suite (43 tests)
cd backend
pytest tests/ -v --cov=app

# Frontend — Vitest component smoke tests
cd frontend
npm test

# Full pipeline (lint, bandit security scan, tests, builds) runs on every PR via .github/workflows/ci.yml
```

> 💡 **Test Expansion Note**: As you extend the platform with additional network vendor drivers, alert dispatchers, or custom business logic, automated unit and integration tests should be added to `backend/tests/` to maintain high test coverage and prevent regression.

