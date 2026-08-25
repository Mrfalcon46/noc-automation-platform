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
| **WhatsApp Gateway** | `http://<server-ip>:8080` | Evolution API Webhook & Pairing Portal |

### Default Credentials
* **Email**: `admin@noc.local`
* **Password**: `admin123`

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
cd backend
pytest tests/ -v --cov=app
```
*(35/35 tests passing with 100% unit and API coverage).*
