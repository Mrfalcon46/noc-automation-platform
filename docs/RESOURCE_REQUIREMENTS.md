# NOC Automation Platform — Resource & Sizing Requirements

Detailed hardware, compute, storage, and networking requirements for self-hosted and cloud production deployments.

---

## Deployment Tier Sizing

| Scale | Devices | Engineers | Recommended Hardware Spec | Est. Monthly Cloud Cost |
|:---|:---|:---|:---|:---|
| **Small (Starter)** | Up to 200 | 1–5 | 2 vCPU / 4 GB RAM / 50 GB NVMe SSD | ~$24–$48/mo (or free on existing hardware) |
| **Medium (Production)** | 200–1,000 | 5–20 | 4 vCPU / 8 GB RAM / 100 GB NVMe SSD | ~$48–$96/mo |
| **Large (Enterprise)** | 1,000–5,000+ | 20–50+ | 8 vCPU / 16 GB RAM / 200 GB NVMe SSD | ~$96–$200/mo |

---

## Per-Container Memory & CPU Profile

| Container | Base RAM | Peak RAM (Bulk Push) | CPU Characteristics |
|:---|:---:|:---:|:---|
| `noc_postgres` (PostgreSQL 16) | ~250 MB | ~1.5 GB | Disk I/O & Index queries during polling/backups |
| `noc_redis_broker` (Task Queue) | ~30 MB | ~100 MB | Fast in-memory message routing (`noeviction`) |
| `noc_redis_cache` (UI / PubSub / Locks) | ~30 MB | ~100 MB | Cache & WebSocket distributed fanout (`allkeys-lru`) |
| `noc_whatsapp_gateway` (Evolution API) | ~150 MB | ~300 MB | Node.js WhatsApp session manager & QR proxy |
| `noc_backend` (FastAPI 2 Replicas) | ~200 MB / rep | ~400 MB / rep | Non-blocking async I/O via Uvicorn + uvloop |
| `noc_celery_worker_default` (4 workers) | ~150 MB | ~350 MB | Alert polling (60s), ticket creation, sync |
| `noc_celery_worker_config` (2 workers) | ~150 MB | ~600 MB | Netmiko/Nornir switch SSH threads (20 per batch) |
| `noc_celery_beat` (Scheduler) | ~40 MB | ~60 MB | Periodic cron timer dispatch |
| `noc_edge_gateway` (Nginx) | ~20 MB | ~40 MB | Static SPA delivery + reverse proxy |
| **Total System Footprint** | **~1.5 GB** | **~4.5 GB** | **Comfortable on 8 GB RAM / 4 vCPU** |

---

## Storage & Database Retention

| Data Store | Size per Unit | Growth (500 Switches) | 1-Year Retention Strategy |
|:---|:---|:---|:---|
| **Switch Config Backups** | 5–50 KB per snapshot | Weekly: ~2.5 GB / Daily: ~9 GB | Keep last 30 snapshots per device, prune older |
| **Active / Historical Alerts** | ~1 KB per alert | ~50–150 MB/year | Auto-archive cleared alerts older than 90 days |
| **Tickets & Comments** | ~3 KB per ticket | ~50–200 MB/year | Retained indefinitely in PostgreSQL |
| **PostgreSQL WAL & Indexes** | Variable | ~5–10 GB | Handled by standard `pg_dump` backup cron |
| **Total Disk Recommended** | | | **100 GB NVMe SSD** |

---

## Recommended Self-Hosted Server Hardware
* **CPU:** Intel Core i5 (8th Gen+) or AMD Ryzen 5 (3000 Series+)
* **RAM:** 16 GB DDR4 (8 GB minimum)
* **Storage:** 256 GB or 512 GB NVMe SSD
* **OS:** Ubuntu Server 22.04 / 24.04 LTS or Debian 12
* **Network:** Gigabit Ethernet with direct L2/L3 access or WireGuard VPN to switch management subnets.
