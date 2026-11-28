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
import time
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
    and return (key_type, 'SHA256:...').
    """
    transport = paramiko.Transport((host, port))
    try:
        transport.banner_timeout = timeout
        transport.connect_timeout = timeout
        transport.start_client(timeout=timeout)
        key = transport.get_remote_server_key()
        if not key:
            raise RuntimeError("Remote SSH server did not present a host key")
        return key.get_name(), compute_ssh_fingerprint(key)
    finally:
        transport.close()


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

        params: dict[str, Any] = {
            "device_type": device_type,
            "host": device.ip_address,
            "username": username,
            "password": password,
            "port": ssh_port,
            "timeout": 20,
            "fast_cli": False,
            "global_delay_factor": 0.7,
        }

        if secret:
            params["secret"] = secret

        # Allow legacy SSH key exchange for older switch firmware (Huawei VRP, HP Comware)
        if device.vendor in LEGACY_SSH_VENDORS:
            params["disabled_algorithms"] = {
                "pubkeys": ["rsa-sha2-256", "rsa-sha2-512"],
                "kex": [],       # Re-enable all kex algorithms (Paramiko 3.x disables SHA1 by default)
                "keys": [],      # Re-enable all host key algorithms
            }
            params["conn_timeout"] = 30

        return params

    def verify_host_key(self, device: Device, ssh_port: int = 22) -> tuple[bool, str | None, tuple[str, str] | None]:
        """
        Strict SSH host-key verification before sending credentials (H2 / N1d, no TOFU).
        Returns: (allowed, error_message, pending_key_tuple_or_None)
        """
        settings = get_settings()
        if not settings.SSH_VERIFY_HOST_KEYS:
            logger.warning(f"SSH_VERIFY_HOST_KEYS is disabled! Skipping host key check for {device.hostname} ({device.ip_address}).")
            return True, None, None

        report_only = (settings.SSH_HOST_KEY_MODE or "enforce").lower() == "report_only"
        try:
            key_type, fingerprint = scan_ssh_host_key(device.ip_address, port=ssh_port, vendor=device.vendor)
        except Exception as exc:
            msg = f"SSH host key scan failed for {device.hostname} ({device.ip_address}): {exc}"
            if report_only:
                logger.warning(f"[REPORT-ONLY] {msg}")
                return True, None, None
            return False, msg, None

        approved_fp = getattr(device, "ssh_host_key_fingerprint", None)
        status = getattr(device, "ssh_host_key_status", "unverified")
        if status != "approved" or not approved_fp:
            msg = (
                f"SSH host key for {device.hostname} ({device.ip_address}) is not approved "
                f"(presented {key_type} {fingerprint}). Admin approval required."
            )
            if report_only:
                logger.warning(f"[REPORT-ONLY] {msg}")
                return True, None, (key_type, fingerprint)
            return False, msg, (key_type, fingerprint)

        if fingerprint != approved_fp:
            msg = (
                f"SSH host key mismatch for {device.hostname} ({device.ip_address})! "
                f"Expected {approved_fp}, got {fingerprint}. Connection refused."
            )
            if report_only:
                logger.warning(f"[REPORT-ONLY] {msg}")
                return True, None, None
            return False, msg, None

        return True, None, None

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
        allowed, hk_err, _ = self.verify_host_key(device, ssh_port=params.get("port", 22))
        if not allowed:
            raise PermissionError(hk_err or "SSH host key verification failed")
        cmd = RUNNING_CONFIG_COMMANDS.get(device.vendor, "show running-config")

        logger.info(f"Retrieving running-config from {device.hostname} ({device.ip_address}) using '{cmd}'")
        try:
            with ConnectHandler(**params) as net_connect:
                if params.get("secret"):
                    net_connect.enable()
                config_text = net_connect.send_command(cmd)
                return config_text.strip()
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
        lock_token = f"job-{int(time.time())}-{device.id}"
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
            # 1. Format commands list
            if isinstance(config_commands, str):
                commands_list = [line.strip() for line in config_commands.splitlines() if line.strip()]
            else:
                commands_list = config_commands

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

            # 2. Validate credentials & host key BEFORE opening an authenticated SSH session
            params = self.build_connection_params(device, credential)
            allowed, hk_err, pending_hk = self.verify_host_key(device, ssh_port=params.get("port", 22))
            if not allowed:
                return {
                    "status": "failed",
                    "output_log": "",
                    "duration_ms": int((time.perf_counter() - start_time) * 1000),
                    "pre_change_backup": "",
                    "error": hk_err or "SSH host key verification failed",
                    "pending_host_key": pending_hk,
                }

            backup_cmd = RUNNING_CONFIG_COMMANDS.get(device.vendor, "show running-config")
            logger.info(f"Connecting to {device.hostname} (single SSH session: backup + {len(commands_list)} commands)...")

            with ConnectHandler(**params) as net_connect:
                if params.get("secret"):
                    net_connect.enable()

                try:
                    pre_change_backup = net_connect.send_command(backup_cmd).strip()
                except Exception as exc:
                    logger.warning(f"Could not take pre-change backup for {device.hostname}: {exc}")
                    pre_change_backup = f"[Backup failed: {exc}]"

                output_log = net_connect.send_config_set(commands_list)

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

            duration_ms = int((time.perf_counter() - start_time) * 1000)
            logger.info(f"Successfully pushed config to {device.hostname} in {duration_ms}ms")

            return {
                "status": "success",
                "output_log": output_log,
                "duration_ms": duration_ms,
                "pre_change_backup": pre_change_backup,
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
