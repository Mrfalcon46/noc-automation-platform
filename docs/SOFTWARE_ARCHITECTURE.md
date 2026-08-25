# NOC Automation Platform — Software Architecture & Technology Map

Complete breakdown of all core software technologies, architectural components, and multi-vendor network drivers.

---

## Architecture Topology

```
+-------------------------------------------------------------------------------+
|                                 USER LAYER                                    |
|   - React 18 TypeScript SPA (Vite + TanStack Table + Recharts + Lucide)        |
|   - Terminal CLI Binary (Click + Rich)                                        |
+---------------------------------------+---------------------------------------+
                                        |
                                        | HTTP / WebSocket
                                        v
+-------------------------------------------------------------------------------+
|                              EDGE GATEWAY (Nginx)                             |
|   - Static SPA Delivery (Port 80/443)                                         |
|   - Reverse Proxy to FastAPI Backend (/api/v1)                                |
|   - Dynamic DNS Resolver (127.0.0.11) + WebSocket Upgrade Proxy (/ws/events)  |
+---------------------------------------+---------------------------------------+
                                        |
                                        v
+-------------------------------------------------------------------------------+
|                            FASTAPI REST/WS BACKEND                            |
|   - Single Uvicorn instances per replica container                            |
|   - OAuth2 / JWT Authentication (passlib + python-jose)                       |
|   - Fernet AES-128 Encrypted Credential Vault                                 |
|   - Sandboxed Jinja2 Template Engine (RCE Prevention)                         |
|   - Dual Database Engine: asyncpg (FastAPI) & psycopg2 (Celery/CLI)           |
+-------------------+-------------------+-------------------+-------------------+
                    |                   |                   |
                    v                   v                   v
+-----------------------+ +-----------------------+ +-----------------------+
|     POSTGRESQL 16     | |     REDIS BROKER      | |      REDIS CACHE      |
|   - Persistent Data   | |   - Celery Tasks      | |   - UI Cache & Locks  |
|   - 14 Core Models    | |   - noeviction policy | |   - LRU Eviction      |
|   - Config Backups    | |   - Task Durability   | |   - Pub/Sub Fanout    |
+-----------------------+ +-----------+-----------+ +-----------+-----------+
                                      |                         ^
                                      v                         |
                    +-------------------------------------+     |
                    |         CELERY WORKER POOL          |     |
                    |  1. Default Queue: Alerts/Sync/Msg  |-----+
                    |  2. Config Queue: Netmiko/Nornir    |
                    |  3. Beat: 60s Polling / Schedules   |
                    +------------------+------------------+
                                       |
                     +-----------------+-----------------+
                     |                                   |
                     v                                   v
+-------------------------------------+ +-------------------------------------+
|        LIBRENMS INTEGRATION         | |      WHATSAPP GATEWAY (EVOLUTION)   |
|   - 60s Alert Polling               | |   - Self-Hosted Docker Gateway      |
|   - Idempotent Ingestion            | |   - Interactive Alert Delivery      |
|   - Automatic Device Sync           | |   - Automatic SMTP Fallback         |
+-------------------------------------+ +-------------------------------------+
```

---

## Multi-Vendor Network Driver Support (Netmiko & Nornir)

The platform supports 50+ network hardware vendors over SSH and Telnet:

| Vendor / OS | SSH Driver (`device_type`) | Telnet Driver (`device_type`) |
|:---|:---|:---|
| **Cisco IOS** | `cisco_ios` | `cisco_ios_telnet` |
| **Cisco NX-OS** | `cisco_nxos` | `cisco_nxos_telnet` |
| **Cisco IOS-XE** | `cisco_xe` | `cisco_xe_telnet` |
| **Cisco IOS-XR** | `cisco_xr` | `cisco_xr_telnet` |
| **Juniper Junos** | `juniper_junos` | `juniper_junos_telnet` |
| **ArubaOS-CX / Switch** | `aruba_os` | `aruba_os_telnet` |
| **HP ProCurve / Provision** | `hp_procurve` | `hp_procurve_telnet` |
| **HP Comware** | `hp_comware` | `hp_comware_telnet` |
| **Huawei VRP** | `huawei` | `huawei_telnet` |
| **Huawei VRPv8** | `huawei_vrpv8` | `huawei_vrpv8_telnet` |
| **MikroTik RouterOS** | `mikrotik_routeros` | `mikrotik_routeros_telnet` |
| **Arista EOS** | `arista_eos` | `arista_eos_telnet` |
| **Dell OS6 / PowerConnect** | `dell_powerconnect` | `dell_powerconnect_telnet` |
| **Dell OS9 / Force10** | `dell_force10` | `dell_force10_telnet` |
| **Dell OS10** | `dell_os10` | `dell_os10_telnet` |
| **Fortinet FortiOS** | `fortinet` | `fortinet_telnet` |
| **Palo Alto PAN-OS** | `paloalto_panos` | `paloalto_panos_telnet` |
| **Extreme EXOS** | `extreme_exos` | `extreme_exos_telnet` |
| **Extreme VOSS / BOSS** | `extreme_vsp` | `extreme_vsp_telnet` |
| **Ruckus / Brocade ICX** | `ruckus_fastiron` | `ruckus_fastiron_telnet` |
| **Alcatel-Lucent AOS** | `alcatel_aos` | `alcatel_aos_telnet` |
| **Ubiquiti EdgeSwitch** | `ubiquiti_edgeswitch` | `ubiquiti_edgeswitch_telnet` |
| **VyOS** | `vyos` | `vyos_telnet` |

---

## 4-Step Config Push Safety Engine

```
[ Step 1: Target Selection ]
  └── Select devices by Site, Group, Vendor, or Subnet

[ Step 2: Operation Definition ]
  └── Choose pre-built form (VLAN, Port, ACL, Banner, NTP) or Raw CLI / Jinja2 Template

[ Step 3: Pre-Execution Safety & Dry-Run ]
  ├── Acquire Redis Distributed Lock (SET lock:device:{id} {job_id} NX EX 3600)
  ├── Netmiko connects & fetches `show running-config`
  ├── Snapshot saved to PostgreSQL `config_backups.config_text`
  └── Side-by-side Visual Diff Preview generated for approval

[ Step 4: Parallel Execution & Auto-Rollback ]
  ├── Nornir threads push config to devices in parallel (batching: 20 switches/batch)
  ├── Output captured & parsed for CLI error strings
  └── IF ERROR DETECTED:
        └── Automatic 1-Click Rollback pushes pre-execution backup snapshot to restore state
```
