"""
Jinja2 Configuration Template Engine & Diff Generator.

Provides:
  - Strict Jinja2 template rendering with custom network filters
  - Template variable validation
  - Unified configuration diff generation (difflib)
  - Built-in templates for multi-vendor network operations
"""

import difflib
import hashlib
import ipaddress
import re
from typing import Any

import jinja2
from jinja2 import sandbox as jinja2_sandbox

from app.core.logging import get_logger
from app.schemas.config_job import validate_guided_params
from app.services.command_guardrails import validate_commands

logger = get_logger("template_engine")


# ── Built-in Starter Templates ───────────────────────────────────
DEFAULT_TEMPLATES = {
    "cisco_ios_vlan": {
        "name": "Cisco IOS - Create / Update VLAN",
        "vendor": "cisco_ios",
        "description": "Standard VLAN creation and name assignment for Cisco IOS switches",
        "content": """vlan {{ vlan_id }}
 name {{ vlan_name }}
 state active
{% if ip_address and subnet_mask %}
interface Vlan{{ vlan_id }}
 description Gateway for {{ vlan_name }}
 ip address {{ ip_address }} {{ subnet_mask }}
 no shutdown
{% endif %}
""",
        "variables_schema": {
            "vlan_id": {"type": "integer", "required": True, "description": "VLAN ID (1-4094)"},
            "vlan_name": {"type": "string", "required": True, "description": "VLAN Name (alphanumeric)"},
            "ip_address": {"type": "string", "required": False, "description": "Optional SVI IP address"},
            "subnet_mask": {"type": "string", "required": False, "description": "Optional SVI Subnet mask"},
        },
    },
    "cisco_ios_port_description": {
        "name": "Cisco IOS - Interface Configuration",
        "vendor": "cisco_ios",
        "description": "Configure switchport access/trunk, description, and admin state",
        "content": """interface {{ interface_name }}
 description {{ description }}
{% if port_mode == 'access' %}
 switchport mode access
 switchport access vlan {{ vlan_id }}
{% elif port_mode == 'trunk' %}
 switchport mode trunk
{% if allowed_vlans %}
 switchport trunk allowed vlan {{ allowed_vlans }}
{% endif %}
{% endif %}
{% if admin_down %}
 shutdown
{% else %}
 no shutdown
{% endif %}
""",
        "variables_schema": {
            "interface_name": {"type": "string", "required": True, "description": "e.g. GigabitEthernet0/1"},
            "description": {"type": "string", "required": True, "description": "Port description"},
            "port_mode": {"type": "string", "required": False, "description": "access or trunk"},
            "vlan_id": {"type": "integer", "required": False, "description": "Access VLAN ID"},
            "allowed_vlans": {"type": "string", "required": False, "description": "Trunk allowed VLANs list"},
            "admin_down": {"type": "boolean", "required": False, "description": "Shutdown port if true"},
        },
    },
    "cisco_ios_syslog_ntp": {
        "name": "Cisco IOS - NTP & Syslog Provisioning",
        "vendor": "cisco_ios",
        "description": "Configure centralized NTP and Syslog server logging targets",
        "content": """ntp server {{ ntp_server }}
logging buffered 64000 informational
logging trap warnings
logging host {{ syslog_server }}
service timestamps log datetime msec
service timestamps debug datetime msec
""",
        "variables_schema": {
            "ntp_server": {"type": "string", "required": True, "description": "NTP server IP or hostname"},
            "syslog_server": {"type": "string", "required": True, "description": "Syslog server IP"},
        },
    },
}


class TemplateEngine:
    """Jinja2 rendering engine for network device configuration automation.

    Security (C-1): uses ``jinja2.sandbox.SandboxedEnvironment`` which blocks
    access to private/dunder attributes (``__class__``, ``__globals__``,
    ``__subclasses__`` ...), preventing Server-Side Template Injection / RCE.
    ``range``/``cycler`` introspection payloads therefore raise instead of execute.
    """

    def __init__(self):
        self.env = jinja2_sandbox.SandboxedEnvironment(
            undefined=jinja2.StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
            keep_trailing_newline=True,
        )
        self._register_custom_filters()

    def _register_custom_filters(self):
        """Register custom Jinja2 filters for networking."""
        self.env.filters["strip_lines"] = lambda text: "\n".join(
            line.strip() for line in text.splitlines() if line.strip()
        )

    @staticmethod
    def _validate_var_value(key_path: str, val: Any) -> None:
        """Recursively validate template variable values (str/int/float/bool leaves, no control chars)."""
        if isinstance(val, dict):
            for sub_k, sub_v in val.items():
                sub_k_str = str(sub_k)
                if sub_k_str.startswith("_"):
                    raise ValueError(f"Reserved template variable '{key_path}.{sub_k_str}' starting with '_' is not allowed")
                if any(ord(ch) < 32 or ord(ch) == 127 for ch in sub_k_str):
                    raise ValueError(f"Template variable key '{key_path}.{sub_k_str}' contains disallowed control characters")
                TemplateEngine._validate_var_value(f"{key_path}.{sub_k_str}", sub_v)
            return
        if isinstance(val, list):
            for idx, item in enumerate(val):
                TemplateEngine._validate_var_value(f"{key_path}[{idx}]", item)
            return
        if isinstance(val, (bool, int, float)):
            return
        if isinstance(val, str):
            if any(ord(ch) < 32 or ord(ch) == 127 for ch in val):
                raise ValueError(f"Template variable '{key_path}' contains disallowed newline or control characters")
            return
        raise ValueError(
            f"Template variable '{key_path}' has unsupported type '{type(val).__name__}'; "
            "only str, int, float, bool, list, and dict are allowed"
        )

    @classmethod
    def validate_variables_recursive(cls, variables: dict[str, Any] | None) -> None:
        """Validate all keys and nested values in a template variables dictionary."""
        for k, val in (variables or {}).items():
            k_str = str(k)
            if k_str.startswith("_"):
                raise ValueError(f"Reserved template variable '{k_str}' starting with '_' is not allowed")
            if any(ord(ch) < 32 or ord(ch) == 127 for ch in k_str):
                raise ValueError(f"Template variable key '{k_str}' contains disallowed control characters")
            cls._validate_var_value(k_str, val)

    def render(self, template_content: str, variables: dict[str, Any] | None = None) -> str:
        """
        Render a Jinja2 template string using the supplied variables dictionary.
        Raises ValueError with descriptive context if undefined variables or syntax errors occur.
        """
        variables = variables or {}
        self.validate_variables_recursive(variables)
        try:
            template = self.env.from_string(template_content)
            rendered = template.render(**variables)
            # Validate rendered CLI against command guardrails (N5)
            validate_commands(rendered)
            # Ensure trailing newline and clean formatting
            return rendered.strip() + "\n"
        except jinja2.UndefinedError as exc:
            logger.error(f"Template rendering failed due to missing variable: {exc}")
            raise ValueError(f"Missing required template variable: {exc}") from exc
        except jinja2.TemplateSyntaxError as exc:
            logger.error(f"Template syntax error at line {exc.lineno}: {exc}")
            raise ValueError(f"Template syntax error on line {exc.lineno}: {exc.message}") from exc

    def validate_variables(
        self, variables: dict[str, Any], schema: dict[str, Any] | None
    ) -> list[str]:
        """
        Validate supplied variables against schema definitions.
        Returns a list of error message strings (empty list means valid).
        """
        if not schema:
            return []

        errors = []
        for var_name, rules in schema.items():
            is_required = rules.get("required", False)
            if is_required and (var_name not in variables or variables[var_name] is None or variables[var_name] == ""):
                errors.append(f"Required variable '{var_name}' is missing or empty")

        return errors

    @staticmethod
    def generate_diff(
        baseline_config: str,
        candidate_config: str,
        from_file: str = "running-config",
        to_file: str = "candidate-config",
    ) -> str:
        """
        Generate standard unified diff between running-config and candidate-config.
        """
        baseline_lines = baseline_config.splitlines(keepends=True)
        candidate_lines = candidate_config.splitlines(keepends=True)

        diff = difflib.unified_diff(
            baseline_lines,
            candidate_lines,
            fromfile=from_file,
            tofile=to_file,
            lineterm="\n",
        )
        return "".join(diff)


SUPPORTED_GUIDED_VENDORS = {
    "cisco_ios",
    "cisco_xe",
    "cisco_xr",
    "cisco_nxos",
    "arista_eos",
    "huawei_vrp",
    "huawei",
    "juniper_junos",
    "juniper",
}

_HUAWEI_IFACE_RE = re.compile(
    r"^(?:(?:GigabitEthernet|XGigabitEthernet|Ethernet|Eth-Trunk|MEth)\d+/\d+/\d+(?:\.\d+)?|(?:Vlanif|LoopBack)\d+)\Z"
)
_JUNOS_IFACE_RE = re.compile(
    r"^(?:(?:ge|xe|et|ae)-\d+/\d+/\d+(?:\.\d+)?|(?:lo0|irb)(?:\.\d+)?)\Z"
)
_CISCO_IFACE_RE = re.compile(
    r"^(?:GigabitEthernet|FastEthernet|TenGigabitEthernet|TwentyFiveGigE|FortyGigabitEthernet|HundredGigE|"
    r"Ethernet|Port-channel|Vlan|Loopback|Gi|Fa|Te|Eth|Po)\d+(?:/\d+)*(?:\.\d+)?\Z"
)


def validate_vendor_interface(vendor: str, raw_port: str) -> str:
    """
    Strictly validate an interface name against the target vendor's naming format (N11).
    Does NOT silently rewrite across vendors.
    """
    port = (raw_port or "").strip()
    if not port:
        return ""
    v = (vendor or "").lower().strip()
    if v in ("huawei_vrp", "huawei"):
        if not _HUAWEI_IFACE_RE.fullmatch(port):
            raise ValueError(
                f"Interface '{port}' does not match Huawei VRP format (e.g., GigabitEthernet0/0/1, XGigabitEthernet0/0/1)"
            )
        return port
    if v in ("juniper_junos", "juniper"):
        if not _JUNOS_IFACE_RE.fullmatch(port):
            raise ValueError(
                f"Interface '{port}' does not match Juniper Junos format (e.g., ge-0/0/1, xe-0/0/1)"
            )
        return port
    if v in ("cisco_ios", "cisco_xe", "cisco_xr", "cisco_nxos", "arista_eos"):
        if not _CISCO_IFACE_RE.fullmatch(port):
            raise ValueError(
                f"Interface '{port}' does not match Cisco/Arista format (e.g., GigabitEthernet0/1, Ethernet1)"
            )
        return port
    raise ValueError(f"Guided Builder does not support interface validation for vendor '{vendor}'")


def verify_interface_exists_in_backup(interface_name: str, backup_text: str | None) -> None:
    """Fail early if a device has a latest backup and the target interface does not appear in it."""
    if not backup_text or not interface_name:
        return
    # Look for 'interface <name>' (Cisco/Huawei/Arista) or '<name>' (Junos)
    pattern = re.compile(rf"(?:^|\s)(?:interface\s+)?{re.escape(interface_name)}(?:\s|\{{|$)", re.IGNORECASE | re.MULTILINE)
    if not pattern.search(backup_text):
        raise ValueError(
            f"Interface '{interface_name}' was not found in the device's latest configuration backup"
        )


def _format_acl_addr_cisco(addr: str) -> str:
    if addr == "any":
        return "any"
    if "/" in addr:
        net = ipaddress.IPv4Network(addr, strict=False)
        return f"{net.network_address} {net.hostmask}"
    return f"host {addr}"


def _format_acl_addr_huawei(addr: str) -> str:
    if addr == "any":
        return "any"
    if "/" in addr:
        net = ipaddress.IPv4Network(addr, strict=False)
        return f"{net.network_address} {net.hostmask}"
    return f"{addr} 0"


def _format_acl_addr_junos(addr: str) -> str | None:
    if addr == "any":
        return None
    if "/" in addr:
        return str(ipaddress.IPv4Network(addr, strict=False))
    return f"{addr}/32"


def render_guided_commands(vendor: str, feature: str, params: dict[str, Any]) -> str:
    """
    Validate and render Guided Builder parameters into vendor-native CLI commands per device.
    Raises ValueError for invalid inputs, unsupported vendors/features, or invalid interfaces.
    """
    v = (vendor or "").lower().strip()
    if v not in SUPPORTED_GUIDED_VENDORS:
        raise ValueError(
            f"Guided Builder does not support vendor '{vendor}'. Use a Jinja2 template or Raw CLI instead."
        )

    validated = validate_guided_params(feature, params)
    is_juniper = v in ("juniper_junos", "juniper")
    is_huawei = v in ("huawei_vrp", "huawei")

    if feature == "vlan":
        vlan_id = str(validated.vlan_id)
        name = validated.name
        port = validate_vendor_interface(v, validated.port) if validated.port else ""
        mode = validated.mode.value
        allowed_vlans = validated.allowed_vlans or vlan_id

        if is_juniper:
            lines = [f"set vlans {name} vlan-id {vlan_id}"]
            if port:
                lines.append(f"set interfaces {port} unit 0 family ethernet-switching vlan members {name}")
            return "\n".join(lines)
        if is_huawei:
            lines = [f"vlan {vlan_id}", f" description {name}", " quit"]
            if port:
                lines.append(f"interface {port}")
                if mode == "access":
                    lines.extend([" port link-type access", f" port default vlan {vlan_id}"])
                else:
                    huawei_vlans = re.sub(r"(\d+)-(\d+)", r"\1 to \2", allowed_vlans.replace(",", " "))
                    lines.extend([" port link-type trunk", f" port trunk allow-pass vlan {huawei_vlans}"])
                lines.extend([" undo shutdown", " quit"])
            return "\n".join(lines)
        lines = [f"vlan {vlan_id}", f" name {name}", "exit"]
        if port:
            lines.append(f"interface {port}")
            if mode == "access":
                lines.extend([" switchport mode access", f" switchport access vlan {vlan_id}"])
            else:
                lines.extend([" switchport mode trunk", f" switchport trunk allowed vlan {allowed_vlans}"])
            lines.extend([" no shutdown", "exit"])
        return "\n".join(lines)

    if feature == "interface":
        iface = validate_vendor_interface(v, validated.interface_name)
        desc = validated.description
        admin_state = validated.admin_state.value
        speed = validated.speed.value

        if is_juniper:
            lines = [f'set interfaces {iface} description "{desc}"']
            if admin_state == "shutdown":
                lines.append(f"set interfaces {iface} disable")
            else:
                lines.append(f"delete interfaces {iface} disable")
            return "\n".join(lines)
        if is_huawei:
            admin_cmd = "shutdown" if admin_state == "shutdown" else "undo shutdown"
            lines = [f"interface {iface}", f" description {desc}", f" {admin_cmd}"]
            if speed != "auto":
                lines.append(f" speed {speed}")
            lines.append(" quit")
            return "\n".join(lines)
        lines = [f"interface {iface}", f" description {desc}", f" {admin_state}"]
        if speed != "auto":
            lines.append(f" speed {speed}")
        lines.append("exit")
        return "\n".join(lines)

    if feature == "route":
        net = ipaddress.IPv4Network((validated.destination.strip(), validated.netmask.strip()), strict=True)
        if is_juniper:
            return f"set routing-options static route {net} next-hop {validated.next_hop}"
        if is_huawei:
            return f"ip route-static {net.network_address} {net.netmask} {validated.next_hop}"
        return f"ip route {net.network_address} {net.netmask} {validated.next_hop} {validated.metric}"

    if feature == "acl":
        name = validated.acl_name
        action = validated.action.value
        proto = validated.protocol.value
        src = validated.source
        dst = validated.destination
        port = validated.port

        if is_juniper:
            if action not in ("accept", "discard", "reject"):
                raise ValueError(f"Juniper Junos ACL requires action 'accept', 'discard', or 'reject' (got '{action}')")
            term_hash = hashlib.sha256(f"{name}:{action}:{proto}:{src}:{dst}:{port}".encode()).hexdigest()[:8]
            term_name = f"term_{term_hash}"
            lines = []
            if proto != "ip":
                lines.append(f"set firewall family inet filter {name} term {term_name} from protocol {proto}")
            j_src = _format_acl_addr_junos(src)
            if j_src:
                lines.append(f"set firewall family inet filter {name} term {term_name} from source-address {j_src}")
            j_dst = _format_acl_addr_junos(dst)
            if j_dst:
                lines.append(f"set firewall family inet filter {name} term {term_name} from destination-address {j_dst}")
            if port is not None:
                lines.append(f"set firewall family inet filter {name} term {term_name} from destination-port {port}")
            lines.append(f"set firewall family inet filter {name} term {term_name} then {action}")
            return "\n".join(lines)

        if action not in ("permit", "deny"):
            raise ValueError(f"{vendor} ACL requires action 'permit' or 'deny' (got '{action}')")

        if is_huawei:
            h_src = _format_acl_addr_huawei(src)
            h_dst = _format_acl_addr_huawei(dst)
            rule = f" rule {action} {proto} source {h_src} destination {h_dst}"
            if port is not None:
                rule += f" destination-port eq {port}"
            return f"acl name {name} advance\n{rule}\n quit"

        c_src = _format_acl_addr_cisco(src)
        c_dst = _format_acl_addr_cisco(dst)
        rule = f" {action} {proto} {c_src} {c_dst}"
        if port is not None:
            rule += f" eq {port}"
        return f"ip access-list extended {name}\n{rule}\nexit"

    if feature == "services":
        lines = []
        if is_juniper:
            lines.append(f"set system ntp server {validated.ntp_primary}")
            if validated.dns_primary:
                lines.append(f"set system name-server {validated.dns_primary}")
            if validated.syslog_host:
                lines.append(f"set system syslog host {validated.syslog_host} any any")
            return "\n".join(lines)
        if is_huawei:
            lines.append(f"ntp-service unicast-server {validated.ntp_primary}")
            if validated.ntp_secondary:
                lines.append(f"ntp-service unicast-server {validated.ntp_secondary}")
            if validated.dns_primary:
                lines.append(f"dns server {validated.dns_primary}")
            if validated.syslog_host:
                lines.append(f"info-center loghost {validated.syslog_host}")
            return "\n".join(lines)
        lines.append(f"ntp server {validated.ntp_primary}")
        if validated.ntp_secondary:
            lines.append(f"ntp server {validated.ntp_secondary}")
        if validated.dns_primary:
            lines.append(f"ip name-server {validated.dns_primary}")
        if validated.syslog_host:
            lines.append(f"logging host {validated.syslog_host}")
        return "\n".join(lines)

    if feature == "hostname":
        host = validated.hostname
        banner = validated.banner_motd
        if is_juniper:
            return f"set system host-name {host}"
        if is_huawei:
            return f'sysname {host}\nheader shell information "{banner}"' if banner else f"sysname {host}"
        return f"hostname {host}\nbanner motd #\n{banner}\n#" if banner else f"hostname {host}"

    raise ValueError(f"Unsupported guided_feature '{feature}'")
