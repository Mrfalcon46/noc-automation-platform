# NOC Automation Platform — Security Model

## 1. Roles & Access Control (RBAC)
- **ADMIN**: Full platform administration, credential vault CRUD, default credential assignment, bulk credential assignment, per-job `credential_id` overrides, LibreNMS sync policy (`default_cred_eligible_cidrs`, `sync_allowed_os_types`), device group eligibility & membership, SSH host-key scan/approve/replace, sync IP review (`accept-new-ip`, `reject-new-ip`), `skip_interface_check`, risky CLI command approval (`confirm_risky`), rollback preview/execution, and read-only `GET /api/v1/audit-logs`.
- **ENGINEER**: Can view `id`, `name`, and `allowed_vendors` of credentials (never `username` or secrets), run configuration jobs on approved devices using assigned/eligible credentials, run `Backup now`, view redacted backups and `preview-diff`, run `preflight`, and update only their own engineer profile.
- **VIEWER**: Read-only access to dashboards, device status, and job status/counts. Denied (`403`) on `/credentials`, `/backups`, `/preview-diff`, `/audit-logs`, and all mutating endpoints; job `rendered_config` and `output_log` are stripped (`null`).

## 2. Credential Resolution Order
For each target device in a job (`config_tasks.py` & `/config-jobs/preflight`):
1. **Per-job `credential_id` override** (ADMIN-only, dedicated validated column; `_`-prefixed `variables` keys are rejected with `422`).
2. **Device-assigned `device.credential`**.
3. **Default fallback credential** (`default_ssh_credential_id`), **only** when the device belongs to an admin-approved `DeviceGroup` (`is_default_cred_eligible=true`) or its IP matches `default_cred_eligible_cidrs`.
4. Before any SSH connection, `Credential.allowed_vendors` is enforced against `device.vendor`, and devices with `review_state == "needs_review"` or missing/corrupt credentials fail early.

## 3. SSH Host Key Approval (No TOFU)
- `SSH_VERIFY_HOST_KEYS` defaults to `True` and `SSH_HOST_KEY_MODE` defaults to `"enforce"`.
- `PinnedHostKeyPolicy(paramiko.MissingHostKeyPolicy)` is injected directly into Netmiko (`auto_connect=False`, `system_host_keys=False`, `alt_host_keys=False`) so host key verification runs on the **same** Paramiko connection **before** authentication.
- `scan_ssh_host_key` is used solely for admin enrollment (`POST /devices/{id}/scan-host-key` via `asyncio.to_thread`).
- Blocked sync IP changes flag `review_state="needs_review"` and store `pending_new_ip` while preserving the existing host key pin; `Accept new IP` updates `ip_address` and clears host key approval so a rescan is required.

## 4. Command Guardrails & Template Safety
- `TemplateEngine` uses `jinja2.sandbox.SandboxedEnvironment` and recursively validates all template variables (`str`/`int`/`float`/`bool` leaves, no `_`-prefixed keys, no control characters).
- `validate_commands()` matches destructive commands (`reload`, `rel`, `write erase`, `wr er`, `erase flash:`, `reset saved-configuration`, `delete /force`, `copy ... startup-config`, `configure replace`, `boot system`, shell escapes) at command start (after optional `do `), plus chaining metacharacters (`;`, `&&`, `||`, `` ` ``, `$(`).
- Risky-but-legal commands (`username ... privilege 15`, `snmp-server community ... RW`, `no aaa new-model`, `no ip ssh`, `line vty`) require `ADMIN` + `confirm_risky=true` and are audited.
- `juniper_junos` pushes are refused until a full commit/rollback flow is implemented.

## 5. Surgical Rollback & Secret Redaction
- Rollback (`POST /config-jobs/backups/{backup_id}/rollback`) is **ADMIN-only** and **preview-first**: `confirm=false` returns commands, diff, `drift_warning` (ignoring volatile lines against `post_change` snapshots), `skipped_lines`, and `preview_hash`; `confirm=true` verifies `preview_hash`.
- Never turns `no shutdown`/`undo shutdown` into `shutdown`, never negates sensitive access lines, never auto-negates IOS/IOS-XE VLANs unless `show vlan brief` in the pre-change backup proves the VLAN did not exist, and refuses rollback of a rollback job or backups without `pushed_config`.
- Stored backups redact SNMP communities, TACACS/RADIUS keys, and password/secret/cipher lines in `config_text`, while keeping raw text Fernet-encrypted in `raw_config_encrypted` exclusively for rollback.
