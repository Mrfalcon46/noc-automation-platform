# Changelog

## [Unreleased] — Security Audit Remediation (Phases 1–5)

### Phase 1: Credential & Host Key Security (N1, N2, N9, H2)
- Restricted default credential management, bulk assign, device credential/IP edits, and per-job credential overrides to `ADMIN`.
- Added `audit_logs` append-only table and `GET /api/v1/audit-logs` with recursive secret sanitization.
- Added `PinnedHostKeyPolicy` (no TOFU, strict fingerprint verification before SSH auth) and LibreNMS sync eligibility/IP-change review gating.

### Phase 2: Guided Builder Safety (N3, N6, N11)
- Added strict Pydantic schemas (`extra="forbid"`, ASCII allowlists, `\Z` anchors, strict CIDR/route checks, `allowed_vlans` normalization + ranges, backup interface existence verification, admin `skip_interface_check`).
- Removed browser-side command renderers from `ConfigWizardPage.jsx`; previews use server-side `POST /config-jobs/preview-diff` and reject mixed `raw_commands` + `guided_feature`.

### Phase 3: Command Guardrails & Surgical Rollback (N4, N5)
- Added start-anchored command guardrails (`validate_commands`, `find_risky_commands` with ADMIN `confirm_risky`).
- Enforced ADMIN-only preview+hash-confirmed rollback, `post_change` snapshots & drift detection, `no shutdown` preservation, IOS `show vlan brief` proof for VLAN negation, and `juniper_junos` push refusal.

### Phase 4: Execution Reliability, Redaction & Infrastructure Hardening (H3, H4, M1, M2, M4, M8, M9, M10, N7, N8, N10, N12)
- Aborted device push if pre-change backup fails (H4); isolated worker exceptions (N7); canary-first + max 3 workers + auth circuit breaker (N8); per-vendor SSH delay (N10); `POST /config-jobs/preflight` (N12); `Backup now` & sync IP `Accept`/`Reject`.
- Redacted backup secrets + Fernet-encrypted `raw_config_encrypted` + VIEWER output redaction (H3).
- Moved per-device locks to `noeviction` Redis with UUID tokens (M1); idempotent job redelivery + task time limit (M2); `409`/force credential delete (M4); engineer self-update RBAC (M8); proxy-aware IP rate limiting with fail-open logging (M9); `func.lower(email)` login lookup (M10).

### Phase 5: Dependencies, TLS, Compose & Docs (M5, M6, M7)
- Pinned all backend dependencies with hashed `backend/requirements.lock` (`pip wheel --require-hashes` in `Dockerfile`), added `pip-audit` & `gitleaks` to CI (`python-jose==3.5.0`).
- Enabled TLS 1.2/1.3 (`fullchain.pem`/`privkey.pem`) + HTTP→HTTPS redirect + HSTS-on-HTTPS-only + static asset security headers in `frontend/nginx.conf`, plus `scripts/generate_certs.sh`.
- Removed default `REDIS_PASSWORD`/`FLOWER_PASSWORD` fallbacks, switched Redis healthchecks to `REDISCLI_AUTH`, added CI Fernet key to `_INSECURE_SECRETS`, removed unused `WEBHOOK_SECRET`, and disabled `/api/docs` when `DEBUG=false`.
- **M7**: LibreNMS sync maps unknown OS strings to `"unknown"` (never `"cisco_ios"`), stops falling back/truncating FQDNs into `ip_address`, and flags trusted devices for `needs_review` instead of silently overwriting `vendor` or `ip_address`.
- **M1 & M9**: Dedicated `noeviction` broker Redis DB `/1` for device locks; Nginx overwrites `X-Forwarded-For` with `$remote_addr` and `uvicorn` runs with `--proxy-headers`.
