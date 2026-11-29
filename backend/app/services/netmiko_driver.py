"""
Netmiko SSH Network Driver & Safe Config Push Manager.

Implements:
  - Multi-vendor SSH connection handling via Netmiko ConnectHandler
  - Automatic credential decryption via Fernet AES vault
  - Per-device Redis locking to prevent conflicting concurrent pushes (Contract C5)
  - Mandatory pre-change running-config snapshot retrieval (Contract C10)
  - Execution duration timing and error classification
"""

import base64
import hashlib
import re
import socket
import time
import uuid
from typing import Any

import paramiko
from netmiko import ConnectHandler
from netmiko.exceptions import (
    NetmikoAuthenticationException,
    NetmikoTimeoutException,
)

from app.config import get_settings
from app.core.cache import sync_acquire_device_lock, sync_release_device_lock
from app.core.encryption import decrypt_value
from app.core.logging import get_logger
from app.models.device import Credential, Device
from app.services.command_guardrails import validate_commands

logger = get_logger("netmiko_driver")

# Map internal vendor names to Netmiko device_type strings
NETMIKO_DEVICE_TYPE_MAP = {
    "cisco_ios": "cisco_ios",
    "cisco_xe": "cisco_xe",
    "cisco_xr": "cisco_xr",
    "cisco_nxos": "cisco_nxos",
    "cisco_asa": "cisco_asa",
    "arista_eos": "arista_eos",
    "juniper_junos": "juniper_junos",
    "hp_procurve": "hp_procurve",
    "hp_comware": "hp_comware",
    "huawei_vrp": "huawei_vrp",
    "huawei": "huawei_vrp",
    "fortinet": "fortinet",
    "paloalto_panos": "paloalto_panos",
    "mikrotik_routeros": "mikrotik_routeros",
    "dell_os10": "dell_os10",
    "dell_force10": "dell_force10",
    "dell_powerconnect": "dell_powerconnect",
    "aruba_os": "aruba_os",
    "vyos": "vyos",
    "linux": "linux",
    "frr": "linux",
}

# Vendors that require legacy SSH key exchange algorithms (older firmware)
LEGACY_SSH_VENDORS = {"huawei_vrp", "huawei", "hp_comware", "hp_procurve"}
LEGACY_DISABLED_ALGORITHMS = {
    "pubkeys": ["rsa-sha2-256", "rsa-sha2-512"],
    "kex": [],       # Re-enable all kex algorithms (Paramiko 3.x/4.x disables SHA1 by default)
    "keys": [],      # Re-enable all host key algorithms
}

# Vendor show running-config command mapping
RUNNING_CONFIG_COMMANDS = {
    "cisco_ios": "show running-config",
    "cisco_xe": "show running-config",
    "cisco_xr": "show running-config",
    "cisco_nxos": "show running-config",
    "cisco_asa": "show running-config",
    "arista_eos": "show running-config",
    "juniper_junos": "show configuration",
    "hp_procurve": "show running-config",
    "hp_comware": "display current-configuration",
    "huawei_vrp": "display current-configuration",
    "fortinet": "show full-configuration",
    "paloalto_panos": "show config running",
    "mikrotik_routeros": "/export",
    "dell_os10": "show running-configuration",
    "aruba_os": "show running-config",
    "vyos": "show configuration",
    "linux": "show running-config",
    "frr": "vtysh -c 'show running-config'",
}

# Regex patterns matching CLI syntax errors or execution rejection from switches
CLI_ERROR_PATTERNS = [
    r"% Invalid input detected",
    r"% Incomplete command",
    r"% Ambiguous command",
    r"% Configuration failed",
    r"% Bad (IP|mask|route)",
    r"% Command rejected",
    r"% Authorization failed",
    r"error: configuration check-out failed",
    r"error: commit failed",
    r"syntax error",
    r"\bError:\s+",
    r"\bFAILED:\s+",
]


def compute_ssh_fingerprint(key: paramiko.PKey) -> str:
    """Compute standard OpenSSH SHA-256 fingerprint from a Paramiko PKey."""
    digest = hashlib.sha256(key.asbytes()).digest()
    b64 = base64.b64encode(digest).decode("ascii").rstrip("=")
    return f"SHA256:{b64}"


def scan_ssh_host_key(host: str, port: int = 22, vendor: str = "", timeout: int = 10) -> tuple[str, str]:
    """
    Connect to SSH server with NO credentials solely to retrieve its host key
    and return (key_type, 'SHA256:...'). Used for admin host-key enrollment.
    """
    sock = socket.create_connection((host, port), timeout=timeout)
    sock.settimeout(timeout)
    disabled_algos = None
    if (vendor or "").lower().strip() in LEGACY_SSH_VENDORS:
        disabled_algos = dict(LEGACY_DISABLED_ALGORITHMS)
    transport = paramiko.Transport(sock, disabled_algorithms=disabled_algos)
    try:
        transport.banner_timeout = timeout
        transport.start_client(timeout=timeout)
        key = transport.get_remote_server_key()
        if not key:
            raise RuntimeError("Remote SSH server did not present a host key")
        return key.get_name(), compute_ssh_fingerprint(key)
    finally:
        transport.close()
        sock.close()


class PinnedHostKeyPolicy(paramiko.MissingHostKeyPolicy):
    """Enforce SSH host key pinning on the same Paramiko connection before authentication."""

    def __init__(self, expected_fingerprint: str | None, device_label: str, report_only: bool = False):
        self.expected_fingerprint = expected_fingerprint
        self.device_label = device_label
        self.report_only = report_only
        self.presented_key: tuple[str, str] | None = None

    def missing_host_key(self, client, hostname, key):
        key_type = key.get_name()
        fp = compute_ssh_fingerprint(key)
        self.presented_key = (key_type, fp)
        if not self.expected_fingerprint:
            msg = (
                f"SSH host key for {self.device_label} is not approved "
                f"(presented {key_type} {fp}). Admin approval required."
            )
            if self.report_only:
                logger.warning(f"[REPORT-ONLY] {msg}")
                return
            raise paramiko.SSHException(msg)
        if fp != self.expected_fingerprint:
            msg = (
                f"SSH host key mismatch for {self.device_label}! "
                f"Expected {self.expected_fingerprint}, got {fp}. Connection refused."
            )
            if self.report_only:
                logger.warning(f"[REPORT-ONLY] {msg}")
                return
            raise paramiko.SSHException(msg)


class NetmikoDriver:
    """SSH Automation driver for network switches and routers."""

    @staticmethod
    def build_connection_params(
        device: Device,
        credential: Credential | None = None,
        ssh_port: int = 22,
    ) -> dict[str, Any]:
        """Build and decrypt Netmiko connection parameters. Never sends empty credentials."""
        if not credential or not credential.username or not credential.encrypted_password:
            raise PermissionError("No SSH credential assigned")

        device_type = NETMIKO_DEVICE_TYPE_MAP.get(device.vendor, "cisco_ios")
        username = credential.username
        try:
            password = decrypt_value(credential.encrypted_password)
        except Exception as exc:
            logger.error(f"Failed to decrypt password for credential {credential.name}: {exc}")
            raise PermissionError("No SSH credential assigned") from exc

        if not password:
            raise PermissionError("No SSH credential assigned")

        secret = ""
        enable_secret = getattr(credential, "encrypted_enable_secret", None)
        if enable_secret:
            try:
                secret = decrypt_value(enable_secret)
            except Exception as exc:
                logger.error(f"Failed to decrypt enable secret for credential {credential.name}: {exc}")
                raise PermissionError("No SSH credential assigned") from exc

        settings = get_settings()
        is_legacy = (device.vendor or "").lower().strip() in LEGACY_SSH_VENDORS
        delay_factor = settings.SSH_LEGACY_DELAY_FACTOR if is_legacy else settings.SSH_DEFAULT_DELAY_FACTOR

        params: dict[str, Any] = {
            "device_type": device_type,
            "host": device.ip_address,
            "username": username,
            "password": password,
            "port": ssh_port,
            "timeout": 20,
            "fast_cli": False,
            "global_delay_factor": delay_factor,
        }

        if secret:
            params["secret"] = secret

        # Allow legacy SSH key exchange for older switch firmware (Huawei VRP, HP Comware)
        if is_legacy:
            params["disabled_algorithms"] = dict(LEGACY_DISABLED_ALGORITHMS)
            params["conn_timeout"] = 30

        return params

    @staticmethod
    def _open_pinned_connection(
        device: Device,
        params: dict[str, Any],
    ) -> tuple[Any, PinnedHostKeyPolicy | None]:
        """Open a Netmiko connection with PinnedHostKeyPolicy enforced on the same connection before auth."""
        settings = get_settings()
        if not settings.SSH_VERIFY_HOST_KEYS:
            logger.warning(
                f"SSH_VERIFY_HOST_KEYS is disabled! Skipping host key check for {device.hostname} ({device.ip_address})."
            )
            return ConnectHandler(**params), None

        report_only = (settings.SSH_HOST_KEY_MODE or "enforce").lower() == "report_only"
        approved_fp = (
            getattr(device, "ssh_host_key_fingerprint", None)
            if getattr(device, "ssh_host_key_status", "unverified") == "approved"
            else None
        )
        policy = PinnedHostKeyPolicy(
            expected_fingerprint=approved_fp,
            device_label=f"{device.hostname} ({device.ip_address})",
            report_only=report_only,
        )
        conn_params = {
            **params,
            "auto_connect": False,
            "system_host_keys": False,
            "alt_host_keys": False,
        }
        net_connect = ConnectHandler(**conn_params)
        net_connect.key_policy = policy
        try:
            net_connect._open()
        except paramiko.SSHException as exc:
            exc._presented_host_key = policy.presented_key  # type: ignore[attr-defined]
            raise
        if not report_only and not approved_fp and policy.presented_key is None:
            try:
                net_connect.disconnect()
            except Exception:
                pass
            raise paramiko.SSHException(
                f"SSH host key for {device.hostname} ({device.ip_address}) is not approved. Admin approval required."
            )
        return net_connect, policy

    def backup_running_config(
        self,
        device: Device,
        credential: Credential | None = None,
    ) -> str:
        """
        Connect to device over SSH and retrieve the active running-configuration.
        Contract C10: Snapshot is returned to be saved directly in PostgreSQL `config_text`.
        """
        params = self.build_connection_params(device, credential)
        cmd = RUNNING_CONFIG_COMMANDS.get(device.vendor, "show running-config")

        logger.info(f"Retrieving running-config from {device.hostname} ({device.ip_address}) using '{cmd}'")
        try:
            net_connect, _ = self._open_pinned_connection(device, params)
            with net_connect:
                if params.get("secret"):
                    net_connect.enable()
                config_text = net_connect.send_command(cmd, read_timeout=60)
                return config_text.strip()
        except paramiko.SSHException as exc:
            logger.error(f"SSH host key verification failed on {device.hostname}: {exc}")
            raise PermissionError(str(exc)) from exc
        except NetmikoAuthenticationException as exc:
            logger.error(f"Authentication failed on {device.hostname}: {exc}")
            raise PermissionError(f"SSH authentication failed for device {device.hostname}") from exc
        except NetmikoTimeoutException as exc:
            logger.error(f"Connection timeout on {device.hostname} ({device.ip_address}): {exc}")
            raise TimeoutError(f"Connection timed out reaching device {device.hostname} at {device.ip_address}") from exc
        except Exception as exc:
            logger.error(f"SSH error retrieving config from {device.hostname}: {exc}")
            raise RuntimeError(f"SSH command failed on {device.hostname}: {exc}") from exc

    def push_configuration(
        self,
        device: Device,
        config_commands: list[str] | str,
        credential: Credential | None = None,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """
        Push configuration commands to a network switch with safety controls:
          1. Per-device atomic Redis lock (Contract C5)
          2. Mandatory pre-change running-config backup (Contract C10)
          3. Command batch execution via Netmiko send_config_set()
          4. Execution duration and output logging
        """
        lock_token = str(uuid.uuid4())
        # Signature is (device_id, job_id) — positional to avoid kwarg drift (F-1)
        locked = sync_acquire_device_lock(device.id, lock_token)

        if not locked:
            msg = f"Device {device.hostname} (ID {device.id}) is locked by another active operation. Aborting."
            logger.warning(msg)
            return {
                "status": "failed",
                "output_log": "",
                "duration_ms": 0,
                "pre_change_backup": "",
                "error": msg,
            }

        start_time = time.perf_counter()
        pre_change_backup = ""
        output_log = ""
        error_msg = None

        try:
            # Refuse Junos pushes until a full commit/rollback flow exists (Phase 3 #5)
            if (getattr(device, "vendor", "") or "").lower().strip() in ("juniper_junos", "juniper"):
                return {
                    "status": "failed",
                    "output_log": "",
                    "duration_ms": int((time.perf_counter() - start_time) * 1000),
                    "pre_change_backup": "",
                    "error": "Push to juniper_junos is unsupported until a full commit/rollback flow is implemented",
                }

            # 1. Format & validate commands list against guardrails
            commands_list = validate_commands(config_commands)

            if not commands_list:
                return {
                    "status": "success",
                    "output_log": "No commands to execute.",
                    "duration_ms": int((time.perf_counter() - start_time) * 1000),
                    "pre_change_backup": "",
                    "error": None,
                }

            if dry_run:
                try:
                    pre_change_backup = self.backup_running_config(device, credential)
                except Exception as exc:
                    logger.warning(f"Could not take pre-change backup for {device.hostname}: {exc}")
                    pre_change_backup = f"[Backup failed: {exc}]"
                output_log = "[DRY-RUN PREVIEW]\nCommands that would be pushed:\n" + "\n".join(commands_list)
                return {
                    "status": "success",
                    "output_log": output_log,
                    "duration_ms": int((time.perf_counter() - start_time) * 1000),
                    "pre_change_backup": pre_change_backup,
                    "error": None,
                }

            # 2. Validate credentials & open SSH connection with PinnedHostKeyPolicy enforced before auth
            params = self.build_connection_params(device, credential)
            backup_cmd = RUNNING_CONFIG_COMMANDS.get(device.vendor, "show running-config")
            logger.info(f"Connecting to {device.hostname} (single SSH session: backup + {len(commands_list)} commands)...")

            try:
                net_connect, _ = self._open_pinned_connection(device, params)
            except paramiko.SSHException as hk_exc:
                return {
                    "status": "failed",
                    "output_log": "",
                    "duration_ms": int((time.perf_counter() - start_time) * 1000),
                    "pre_change_backup": "",
                    "error": str(hk_exc),
                    "pending_host_key": (
                        getattr(hk_exc, "_presented_host_key", None)
                        if getattr(device, "ssh_host_key_status", "unverified") != "approved"
                        else None
                    ),
                }

            with net_connect:
                if params.get("secret"):
                    net_connect.enable()

                try:
                    pre_change_backup = net_connect.send_command(backup_cmd, read_timeout=60).strip()
                except Exception as exc:
                    err = f"Pre-change backup failed for {device.hostname}: {exc} — aborting push (Contract C10)"
                    logger.error(err)
                    return {
                        "status": "failed",
                        "output_log": "",
                        "duration_ms": int((time.perf_counter() - start_time) * 1000),
                        "pre_change_backup": "",
                        "error": err,
                    }
                if not pre_change_backup:
                    err = f"Pre-change backup returned empty output for {device.hostname} — aborting push (Contract C10)"
                    logger.error(err)
                    return {
                        "status": "failed",
                        "output_log": "",
                        "duration_ms": int((time.perf_counter() - start_time) * 1000),
                        "pre_change_backup": "",
                        "error": err,
                    }

                if (device.vendor or "").lower().strip() in ("huawei_vrp", "huawei"):
                    net_connect.config_mode()
                    base_p = re.escape(getattr(net_connect, "base_prompt", "") or "HUAWEI")
                    prompt_re = rf"(?:{base_p}.*$|\]|\>)"
                    confirm_re = rf"(?:\[[Yy]/[Nn]\]:|{base_p}.*$|\]|\>)"
                    chunks: list[str] = []
                    for cmd in commands_list:
                        out = net_connect.send_command(
                            cmd,
                            expect_string=confirm_re,
                            strip_prompt=False,
                            strip_command=False,
                            read_timeout=30,
                        )
                        chunks.append(out)
                        if re.search(r"\[[Yy]/[Nn]\]:", out):
                            chunks.append(
                                net_connect.send_command(
                                    "y",
                                    expect_string=prompt_re,
                                    strip_prompt=False,
                                    strip_command=False,
                                    read_timeout=30,
                                )
                            )
                    net_connect.exit_config_mode()
                    output_log = "\n".join(chunks)
                else:
                    output_log = net_connect.send_config_set(commands_list, read_timeout=30)

                # Scan output_log for CLI syntax and execution errors (prevent silent false-positives)
                detected_errors = []
                for line in output_log.splitlines():
                    for pattern in CLI_ERROR_PATTERNS:
                        if re.search(pattern, line, re.IGNORECASE):
                            detected_errors.append(line.strip())
                            break

                if detected_errors:
                    error_msg = f"Device CLI reported syntax/execution error: {'; '.join(detected_errors[:3])}"
                    logger.error(f"{device.hostname}: {error_msg}")
                    duration_ms = int((time.perf_counter() - start_time) * 1000)
                    return {
                        "status": "failed",
                        "output_log": output_log,
                        "duration_ms": duration_ms,
                        "pre_change_backup": pre_change_backup,
                        "error": error_msg,
                    }

                # Save running configuration to startup only if no errors
                try:
                    save_output = net_connect.save_config()
                    output_log += f"\n[Save Config]: {save_output}"
                except Exception as save_exc:
                    output_log += f"\n[Save Config Warning]: {save_exc}"

                # Capture post-change snapshot in the same SSH session (Phase 3 #2)
                post_change_backup = ""
                try:
                    post_change_backup = net_connect.send_command(backup_cmd, read_timeout=60).strip()
                except Exception as post_exc:
                    logger.warning(f"Could not take post-change backup for {device.hostname}: {post_exc}")

            duration_ms = int((time.perf_counter() - start_time) * 1000)
            logger.info(f"Successfully pushed config to {device.hostname} in {duration_ms}ms")

            return {
                "status": "success",
                "output_log": output_log,
                "duration_ms": duration_ms,
                "pre_change_backup": pre_change_backup,
                "post_change_backup": post_change_backup,
                "error": None,
            }

        except NetmikoAuthenticationException as exc:
            error_msg = f"SSH Authentication failed: {exc}"
            logger.error(f"{device.hostname}: {error_msg}")
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            return {
                "status": "failed",
                "output_log": output_log,
                "duration_ms": duration_ms,
                "pre_change_backup": pre_change_backup,
                "error": error_msg,
                "auth_failed": True,
            }
        except NetmikoTimeoutException as exc:
            error_msg = f"SSH Connection timed out: {exc}"
            logger.error(f"{device.hostname}: {error_msg}")
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            return {
                "status": "failed",
                "output_log": output_log,
                "duration_ms": duration_ms,
                "pre_change_backup": pre_change_backup,
                "error": error_msg,
            }
        except Exception as exc:
            error_msg = f"SSH Execution error: {exc}"
            logger.error(f"{device.hostname}: {error_msg}")
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            return {
                "status": "failed",
                "output_log": output_log,
                "duration_ms": duration_ms,
                "pre_change_backup": pre_change_backup,
                "error": error_msg,
            }
        finally:
            sync_release_device_lock(device.id, lock_token)

    def test_login(
        self,
        device: Device,
        credential: Credential | None = None,
    ) -> tuple[bool, str | None]:
        """Connect-and-disconnect SSH login check under the per-device Redis lock (N12)."""
        lock_token = str(uuid.uuid4())
        if not sync_acquire_device_lock(device.id, lock_token):
            return False, f"Device {device.hostname} is locked by another operation"
        try:
            params = self.build_connection_params(device, credential)
            net_connect, _ = self._open_pinned_connection(device, params)
            with net_connect:
                if params.get("secret"):
                    net_connect.enable()
            return True, None
        except Exception as exc:
            return False, str(exc)
        finally:
            sync_release_device_lock(device.id, lock_token)

    def rollback_device(
        self,
        device: Device,
        backup_config_text: str,
        credential: Credential | None = None,
    ) -> dict[str, Any]:
        """
        Push pre-change snapshot back to device to restore previous configuration.
        """
        logger.info(f"Triggering automated rollback on {device.hostname} ({device.ip_address})")
        return self.push_configuration(
            device=device,
            config_commands=backup_config_text,
            credential=credential,
        )
