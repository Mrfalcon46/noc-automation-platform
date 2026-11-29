# NOC Automation & Network Incident Orchestration Platform

An automated Network Operations Center (NOC) platform integrating **LibreNMS** (port `8080`) network telemetry, automated incident ticketing, engineer assignment, and **Netmiko** switch configuration automation with strict security controls.

---

## Architectural Overview

```
 ┌─────────────────────────────────────────────────────────────────────────────┐
 │                NOC Edge Gateway (Nginx :80 -> :443 HTTPS)                   │
 └───────────────────────┬─────────────────────────────┬───────────────────────┘
                         │                             │
               ┌─────────▼─────────┐         ┌─────────▼─────────┐
               │ React + Vite SPA  │         │ FastAPI REST / WS │
               └───────────────────┘         └─────────┬─────────┘
                                                       │
                         ┌─────────────────────────────┼─────────────────────────────┐
                         │                             │                             │
               ┌─────────▼─────────┐         ┌─────────▼─────────┐         ┌─────────▼─────────┐
               │ Celery Default    │         │ Celery Config     │         │ External Services │
               │ (Alerts & Notify) │         │ (Isolated Queue)  │         │ (LibreNMS :8080)  │
               └─────────┬─────────┘         └─────────┬─────────┘         └───────────────────┘
                         │                             │
                         └──────────────┬──────────────┘
                                        │
                         ┌──────────────▼──────────────┐
                         │ PostgreSQL 16 & Redis 7     │
                         │ Broker DB 0 / Locks DB 1    │
                         └─────────────────────────────┘
```

---

## Security & Operations Highlights

* **HTTPS & TLS Certificates**: Nginx terminates TLS 1.2/1.3 on `:443` (`/etc/nginx/certs/fullchain.pem` & `privkey.pem`) and redirects `:80` to HTTPS. `start_noc.sh` automatically runs `scripts/generate_certs.sh` to create a self-signed SAN certificate if missing.
* **Roles (RBAC)**:
  * **ADMIN**: Full inventory/credential vault management, default credential & bulk assign, LibreNMS sync policy & `needs_review` IP `Accept`/`Reject`, SSH host key scan/approve/replace, `skip_interface_check`, `confirm_risky`, rollback preview/execution, and `GET /api/v1/audit-logs`.
  * **ENGINEER**: Run config jobs on approved devices, `Backup now`, `preflight`, `preview-diff`, and self-profile updates.
  * **VIEWER**: Read-only status and job counts; denied (`403`) on credentials, backups, diffs, and audit logs.
* **SSH Host Key Approval (No TOFU)**: `PinnedHostKeyPolicy` verifies the server fingerprint on the **same** Paramiko connection before authentication. Unapproved or mismatched keys abort before credentials are sent.
* **Command Guardrails**: Start-anchored validation blocks destructive commands (`reload`, `rel`, `do reload`, `write erase`, `wr er`, `erase flash:`, `reset saved-configuration`, `copy ... startup-config`, `configure replace`, `boot system`, shell escapes). Risky commands (`username ... privilege 15`, `snmp-server community ... RW`, `no aaa new-model`, `no ip ssh`, `line vty`) require `ADMIN` + `confirm_risky=true`.
* **Surgical Rollback Preview**: Rollback is `ADMIN`-only and preview-first (`confirm=false` returns commands, diff, `drift_warning`, `skipped_lines`, and `preview_hash`; `confirm=true` verifies `preview_hash`).
* **Supported Vendors**: Cisco IOS / IOS-XE / NX-OS, Arista EOS, **Huawei VRP**, HP ProCurve / Comware, MikroTik, Fortinet, Palo Alto, Dell, VyOS, and Linux/FRR. **Juniper Junos** pushes are currently refused until a full commit/rollback flow is implemented.

See [docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md) for full details.
