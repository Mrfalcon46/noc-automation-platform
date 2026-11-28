"""
Jinja2 Configuration Template Engine & Diff Generator.

Provides:
  - Strict Jinja2 template rendering with custom network filters
  - Template variable validation
  - Unified configuration diff generation (difflib)
  - Built-in templates for multi-vendor network operations
"""

import difflib
from typing import Any

import jinja2
from jinja2 import sandbox as jinja2_sandbox

from app.core.logging import get_logger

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

    def render(self, template_content: str, variables: dict[str, Any] | None = None) -> str:
        """
        Render a Jinja2 template string using the supplied variables dictionary.
        Raises ValueError with descriptive context if undefined variables or syntax errors occur.
        """
        variables = variables or {}
        try:
            template = self.env.from_string(template_content)
            rendered = template.render(**variables)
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


def normalize_interface_name(vendor: str, raw_port: str) -> str:
    """
    Translate interface names across network switch vendors for mixed-vendor bulk jobs.
    Examples:
      - 'GigabitEthernet0/1' -> 'GigabitEthernet0/0/1' (Huawei), 'ge-0/0/1' (Juniper)
      - 'TenGigabitEthernet0/1' or 'XGigabitEthernet0/1' -> 'XGigabitEthernet0/0/1' (Huawei), 'xe-0/0/1' (Juniper)
      - '24' -> 'GigabitEthernet0/0/24' (Huawei), 'ge-0/0/24' (Juniper), 'GigabitEthernet0/24' (Cisco)
    """
    import re

    port = (raw_port or "").strip()
    if not port:
        return ""

    v = (vendor or "cisco_ios").lower().strip()
    is_juniper = v in ("juniper_junos", "juniper")
    is_huawei = v in ("huawei_vrp", "huawei", "hp_comware")

    # Plain number like "1" or "24"
    if re.fullmatch(r"\d+", port):
        if is_juniper:
            return f"ge-0/0/{port}"
        if is_huawei:
            return f"GigabitEthernet0/0/{port}"
        return f"GigabitEthernet0/{port}"

    # 10G patterns: XGigabitEthernet0/1, TenGigabitEthernet0/1, xe-0/0/1
    m_10g = re.match(r"^(?:x?gigabitethernet|tengigabitethernet|te|xge|xe-)(?:(\d+)/)?(?:(\d+)/)?(\d+)$", port, re.I)
    is_10g = bool(re.match(r"^(?:xgigabitethernet|tengigabitethernet|xge|te|xe-)", port, re.I))
    if is_10g and m_10g:
        num = m_10g.group(3)
        slot = m_10g.group(1) or "0"
        sub = m_10g.group(2) or "0"
        if is_juniper:
            return f"xe-{slot}/{sub}/{num}"
        if is_huawei:
            return f"XGigabitEthernet{slot}/{sub}/{num}"
        return f"TenGigabitEthernet{slot}/{num}" if m_10g.group(2) is None else f"TenGigabitEthernet{slot}/{sub}/{num}"

    # 1G patterns: GigabitEthernet0/1, GigabitEthernet0/0/1, Gi0/1, ge-0/0/1
    m_1g = re.match(r"^(?:gigabitethernet|gi|ge-)(?:(\d+)/)?(?:(\d+)/)?(\d+)$", port, re.I)
    if m_1g:
        num = m_1g.group(3)
        slot = m_1g.group(1) or "0"
        has_mid = m_1g.group(2) is not None
        mid = m_1g.group(2) or "0"
        if is_juniper:
            return f"ge-{slot}/{mid}/{num}"
        if is_huawei:
            return f"GigabitEthernet{slot}/{mid}/{num}"
        return f"GigabitEthernet{slot}/{mid}/{num}" if (has_mid and slot != "0") else f"GigabitEthernet{slot}/{num}"

    return port


def render_guided_commands(vendor: str, feature: str, params: dict[str, Any]) -> str:
    """
    Render Guided Builder parameters into vendor-native CLI commands per device.
    Supports mixed-vendor bulk operations (Huawei VRP, Juniper Junos, Cisco/Arista/HP).
    """
    v = (vendor or "cisco_ios").lower().strip()
    is_juniper = v in ("juniper_junos", "juniper")
    is_huawei = v in ("huawei_vrp", "huawei", "hp_comware")

    if feature == "vlan":
        vlan_id = str(params.get("vlan_id", "100")).strip()
        name = (params.get("name") or f"VLAN_{vlan_id}").strip()
        port = normalize_interface_name(v, params.get("port") or "")
        mode = params.get("mode", "access")
        allowed_vlans = (params.get("allowed_vlans") or vlan_id).strip()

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
                    lines.extend([" port link-type trunk", f" port trunk allow-pass vlan {allowed_vlans.replace(',', ' ')}"])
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
        iface = normalize_interface_name(v, params.get("interface_name") or "")
        desc = (params.get("description") or "").strip()
        admin_state = params.get("admin_state", "no shutdown")
        speed = params.get("speed", "auto")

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
            if speed and speed != "auto":
                lines.append(f" speed {speed}")
            lines.append(" quit")
            return "\n".join(lines)
        lines = [f"interface {iface}", f" description {desc}", f" {admin_state}"]
        if speed and speed != "auto":
            lines.append(f" speed {speed}")
        lines.append("exit")
        return "\n".join(lines)

    if feature == "route":
        dest = (params.get("destination") or "").strip()
        mask = (params.get("netmask") or "").strip()
        nh = (params.get("next_hop") or "").strip()
        metric = str(params.get("metric") or "1").strip()
        if is_juniper:
            return f"set routing-options static route {dest}/{mask} next-hop {nh}"
        if is_huawei:
            return f"ip route-static {dest} {mask} {nh}"
        return f"ip route {dest} {mask} {nh} {metric}"

    if feature == "acl":
        name = (params.get("acl_name") or "ACL_NOC").strip()
        action = params.get("action", "permit")
        proto = params.get("protocol", "ip")
        src = (params.get("source") or "any").strip()
        dst = (params.get("destination") or "any").strip()
        port = (params.get("port") or "").strip()
        if is_juniper:
            return (
                f"set firewall family inet filter {name} term 10 from source-address {src}\n"
                f"set firewall family inet filter {name} term 10 then {action}"
            )
        if is_huawei:
            return f"acl name {name} advance\n rule {action} {proto} source {src} destination {dst}\n quit"
        rule = f" {action} {proto} {src} {dst}"
        if port and port != "any":
            rule += f" eq {port}"
        return f"ip access-list extended {name}\n{rule}\nexit"

    if feature == "services":
        ntp1 = (params.get("ntp_primary") or "").strip()
        ntp2 = (params.get("ntp_secondary") or "").strip()
        dns = (params.get("dns_primary") or "").strip()
        syslog = (params.get("syslog_host") or "").strip()
        lines = []
        if is_juniper:
            if ntp1:
                lines.append(f"set system ntp server {ntp1}")
            if dns:
                lines.append(f"set system name-server {dns}")
            if syslog:
                lines.append(f"set system syslog host {syslog} any any")
            return "\n".join(lines)
        if is_huawei:
            if ntp1:
                lines.append(f"ntp-service unicast-server {ntp1}")
            if ntp2:
                lines.append(f"ntp-service unicast-server {ntp2}")
            if dns:
                lines.append(f"dns server {dns}")
            if syslog:
                lines.append(f"info-center loghost {syslog}")
            return "\n".join(lines)
        if ntp1:
            lines.append(f"ntp server {ntp1}")
        if ntp2:
            lines.append(f"ntp server {ntp2}")
        if dns:
            lines.append(f"ip name-server {dns}")
        if syslog:
            lines.append(f"logging host {syslog}")
        return "\n".join(lines)

    if feature == "hostname":
        host = (params.get("hostname") or "").strip()
        banner = (params.get("banner_motd") or "").strip()
        if is_juniper:
            return f"set system host-name {host}"
        if is_huawei:
            return f'sysname {host}\nheader shell information "{banner}"'
        return f"hostname {host}\nbanner motd #\n{banner}\n#"

    return ""
