# Bulk Switch Configuration — Complete UI & Workflow Specification

The config push module is a **4-step wizard** that guides users through selecting devices, choosing operations, previewing commands, and executing with live tracking.

---

## Wizard Flow Overview

```
[ Step 1: Select Target Devices ]
       │
       ▼
[ Step 2: Choose Operation (43 Built-In or Raw CLI / Jinja2) ]
       │
       ▼
[ Step 3: Pre-Execution Safety Check & Visual Diff Preview ]
       │
       ▼
[ Step 4: Parallel Execution & Live Streaming ]
       ├── If Success ➔ Verification & Report Generation
       └── If Failure ➔ 1-Click Rollback Restoring Pre-Push Snapshot
```

---

## Step 1: Select Target Devices
Three flexible selection mechanisms:
1. **Search & Checkbox Grid:** Filter by Site, Vendor, Status (Online/Offline), Subnet.
2. **Device Groups:** Pick pre-defined groups (e.g. "Core-Switches", "Branch-BLR", "Access-VLAN-10").
3. **CSV Upload:** Upload a roster of IP addresses or hostnames.
4. **Protocol Selector:** SSH (Port 22 default) or Telnet (Port 23) per batch.

---

## Step 2: 43 Pre-Built Operations & Power User Customization

### 1. 🏷️ VLAN Management
* Create VLAN (`vlan <id>`, `name <name>`)
* Delete VLAN (`no vlan <id>`)
* Assign VLAN to Port (Access / Trunk)
* Change Native VLAN on Trunk
* Set Allowed VLANs on Trunk

### 2. 🔌 Interface & Port Management
* Enable / Disable Port (`no shutdown` / `shutdown`)
* Set Port Description (`description <text>`)
* Set Port Speed & Duplex (Auto / 10 / 100 / 1000 / Full / Half)
* Configure Port Channel / LACP Bonding (`channel-group <id> mode active`)
* Set MTU (e.g. 1500, 9000 Jumbo Frames)

### 3. 🔒 Security & AAA
* Set SNMP v2c Community Strings (RO / RW)
* Configure SNMPv3 (Auth/Priv users)
* Configure Access Control Lists (ACLs)
* Change Enable / Privileged Mode Secret
* Configure MAC-based Port Security
* Configure RADIUS / TACACS+ AAA Servers
* Disable Unused Ports (Auto-shut down ports with no link)

### 4. 🌐 Routing & Gateway
* Add Static Route (`ip route <dest> <mask> <gateway>`)
* Configure OSPF Routing (Process ID, Router ID, Areas)
* Configure BGP Peering (AS, Neighbor, Networks)
* Set Default Gateway

### 5. 🌳 Spanning Tree Protocol (STP)
* Set STP Mode (PVST+ / Rapid-PVST / MST)
* Set Root Bridge Priority
* Enable PortFast & BPDU Guard

### 6. ⚙️ System Administration
* Set Hostname & MOTD Banner
* Configure DNS & NTP Servers
* Set Timezone & Syslog Logging Server
* Save Configuration (`write memory` / `copy run start`)
* Firmware Upgrade Trigger (TFTP / SCP upload)

### 7. 🛠️ Power User Custom Modes
* **Raw CLI Editor:** Multi-line code editor with vendor syntax highlighting.
* **Jinja2 Template Engine:** Reusable config templates with dynamic variable inputs evaluated in `SandboxedEnvironment`.

---

## Step 3: Pre-Execution Safety & Visual Diff Preview
* **Pre-Push Backup:** Netmiko captures `show running-config` from every target switch and saves it to PostgreSQL (`config_backups.config_text`).
* **Visual Diff Engine:** Displays side-by-side colorized diff showing exact lines being added (`+`) or removed (`-`).
* **Target Confirmation:** Prominent confirmation modal detailing exact target count, protocol, and rollback safety state.

---

## Step 4: Parallel Execution, Live Streaming & Rollback
* **Execution Engine:** Celery `config` queue invokes Nornir parallel threads (20 concurrent switch sessions per batch).
* **Live WebSocket Feedback:** Real-time progress bar, per-device status chips (Pending, Running, Success, Failed), execution duration timer, and live expandable terminal console logs.
* **1-Click Atomic Rollback:** If any switch returns an error or connection timeout, the operator clicks **"Rollback Failed"** to immediately push the pre-execution backup snapshot back to the switch.
