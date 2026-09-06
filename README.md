# 🚀 NOC Automation & Network Incident Orchestration Platform

An enterprise-grade, automated Network Operations Center (NOC) platform that integrates **LibreNMS** network telemetry, automated incident ticketing, multi-criteria engineer assignment, **Meta WhatsApp Cloud API** incident notifications & 2-way ACK webhooks, and safe **Netmiko/Nornir** switch configuration automation with pre-change backup snapshots.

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
               │ Celery Default    │         │ Celery Config     │         │ External Services │
               │ (Alerts & Notify) │         │ (Isolated Queue)  │         │ (Meta API, Libre) │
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
* **Meta WhatsApp Cloud API (Graph API v20.0+)**: Structured template incident notifications with quick-reply buttons and 2-way interactive webhook commands (`ACK <TICKET>`, `RESOLVE <TICKET>`).
* **Automated Email Fallback (SMTP)**: Instant failover to SMTP email on any non-retryable WhatsApp delivery failure.
* **Modern Dark-Mode Frontend**: Glassmorphism aesthetic, live terminal log streaming, and 4-step configuration push wizard.

> 💡 **Test Expansion Note**: As you extend the platform with additional network vendor drivers, alert dispatchers, or custom business logic, automated unit and integration tests should be added to `backend/tests/` to maintain high test coverage and prevent regression.
